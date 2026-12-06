/** One formal-run process owns the fixed workers' sessions and transient portals. */
import {readFile,writeFile,rename,mkdir,unlink,access} from 'node:fs/promises';
import {dirname,join} from 'node:path';
import {createWorkerSession,advanceSession,acknowledgeDelivery} from './module10_worker_session.mjs';

const initialization=process.argv[2];
const startup=JSON.parse(await readFile(initialization,'utf8'));
const root=join(dirname(initialization),'module10_sessions');
const slots=new Map();
async function exists(path) {
  try {await access(path);return true;} catch(error) {if(error.code==='ENOENT')return false;throw error;}
}
async function atomic(path,value) {
  const temp=path+'.tmp';await writeFile(temp,JSON.stringify(value));await rename(temp,path);
}
for(const worker of [...startup.workers,...(startup.main_worker?[startup.main_worker]:[])]) {
  const record=JSON.parse(await readFile(worker.record_path,'utf8'));
  await mkdir(record.channel,{recursive:true});
  slots.set(worker.worker_id,{record,session:null,busy:false,reply:null});
}
let stopping=null;
process.stdin.on('end',()=>{stopping??='cancelled';});process.stdin.resume();
console.log(JSON.stringify({session_engine_ready:root}));

async function pump(slot) {
  const path=name=>join(slot.record.channel,name+'.json');
  try {
    if(slot.reply) {
      if(!await exists(path('ack')))return;
      const ack=JSON.parse(await readFile(path('ack'),'utf8'));
      if(ack.id!==slot.reply.id)throw new Error('Delivery acknowledgement belongs to another call');
      acknowledgeDelivery(slot.session);
      await unlink(path('input'));await unlink(path('output'));await unlink(path('ack'));
      slot.reply=null;
    }
    if(!await exists(path('input')))return;
    const input=JSON.parse(await readFile(path('input'),'utf8'));
    if(stopping)return;
    slot.session??=createWorkerSession(slot.record,startup);
    let response;
    try {response={id:input.id,...await advanceSession(slot.session,input.method,input.data,input.id,input.assignment_id)};}
    catch(error) {response={id:input.id,error:error.message};}
    if(!stopping){await atomic(path('output'),response);slot.reply=response;}
  } finally {slot.busy=false;}
}

let failure;
try {
  while(!stopping) {
    const stop=join(root,'stop.json');
    if(await exists(stop)) {stopping=JSON.parse(await readFile(stop,'utf8')).completion_state;break;}
    for(const slot of slots.values()) {
      const restart=join(slot.record.channel,'adapter-restart.json');
      if(!slot.restarting && await exists(restart)) {
        slot.restarting=true;
        void (async()=>{
          slot.session?.client.stop();
          if(slot.session)await slot.session.client.closed;
          while(slot.busy)await new Promise(resolve=>setTimeout(resolve,25));
          slot.session=null;await unlink(restart);slot.restarting=false;
        })().catch(error=>{failure=error;stopping='cancelled';});
      }
      if(!slot.busy && !slot.restarting) {
        slot.busy=true;
        slot.pumping=pump(slot).catch(error=>{failure=error;stopping='cancelled';});
      }
    }
    await new Promise(resolve=>setTimeout(resolve,25));
  }
} finally {
  for(const slot of slots.values()) {
    await atomic(join(slot.record.channel,'terminal.json'),{next_action:'run_complete',completion_state:stopping});
    if(stopping!=='completed')slot.session?.client.stop();
  }
  await Promise.all([...slots.values()].flatMap(slot=>[slot.pumping,slot.session?.client.closed]));
}
if(failure) {console.error(failure.stack);process.exit(1);}
process.exit(0);
