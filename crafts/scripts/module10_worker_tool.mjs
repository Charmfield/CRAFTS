/** Private command entry: explicit control and scientific inputs. */
import {readFile,writeFile,link,unlink,access} from 'node:fs/promises';
import {randomUUID} from 'node:crypto';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
const delay=()=>new Promise(resolve=>setTimeout(resolve,25));
async function exists(path) {
  try{await access(path);return true;}catch(error){if(error.code==='ENOENT')return false;throw error;}
}
async function publish(path,value) {
  const temp=path+'.'+randomUUID();await writeFile(temp,JSON.stringify(value));
  try{await link(temp,path);}finally{await unlink(temp);}
}
export async function runWorkerAction(recordPath,input,output,waitMs=50000) {
  const {role,channel}=JSON.parse(await readFile(recordPath,'utf8'));
  const fields={receive:['restore'],submit:['data'],transfer:['reason'],...(role==='paper'?{pages:['source_refs']}:{})};
  const method=input?.kind;
  if(!input || typeof input!=='object' || Array.isArray(input) || !Object.hasOwn(fields,method)
    || Object.keys(input).some(k=>!['kind','assignment_id',...fields[method]].includes(k)))
    throw new Error(`Use one explicit role input: ${Object.keys(fields).join(', ')}`);
  if(method!=='receive' && !Object.hasOwn(input,fields[method][0]))throw new Error(`Missing ${fields[method][0]}`);
  if(Object.hasOwn(input,'restore') && typeof input.restore!=='boolean')throw new Error('restore must be boolean');
  if((method!=='receive'||input.restore) && (typeof input.assignment_id!=='string'||!input.assignment_id))
    throw new Error('This input requires the current delivered assignment_id');
  const data=method==='submit'?input.data:Object.fromEntries(fields[method].filter(k=>Object.hasOwn(input,k)).map(k=>[k,input[k]]));
  const path=name=>join(channel,name+'.json');
  while(await exists(path('ack'))&&!await exists(path('terminal')))await delay();
  let unexecuted=null;
  if(!await exists(path('terminal'))) {
    if(await exists(path('input'))) {
      const pending=JSON.parse(await readFile(path('input'),'utf8'));
      if((method!=='receive'||input.restore) && (pending.method!==method || pending.assignment_id!==input.assignment_id || JSON.stringify(pending.data)!==JSON.stringify(data))) {
        unexecuted={operation_id:pending.id,executed:false,message:'The pending operation was retrieved. This new input was not executed.'};
      }
    } else await publish(path('input'),{id:randomUUID(),assignment_id:input.assignment_id,method,data});
  }
  const deadline=performance.now()+waitMs;
  while(!await exists(path('output'))&&!await exists(path('terminal'))) {
    if(performance.now()>=deadline){output.write(JSON.stringify({kind:'wait',...(unexecuted?{unexecuted}:{})}));return;}
    await delay();
  }
  if(await exists(path('terminal'))){const terminal=await readFile(path('terminal'),'utf8');output.write(JSON.stringify({kind:'terminal',texts:[terminal],more:false,boundary:JSON.parse(terminal),...(unexecuted?{unexecuted}:{})}));return;}
  const response=JSON.parse(await readFile(path('output'),'utf8'));
  if(response.error){await publish(path('ack'),{id:response.id});throw new Error(response.error);}
  output.write(JSON.stringify({kind:'reply',more:response.more,
    ...(response.boundary?{boundary:response.boundary}:{}),
    ...(unexecuted?{unexecuted}:{}),
    texts:[...response.blocks.filter(block=>block.text!==undefined).map(block=>block.text),
      ...(unexecuted?[JSON.stringify(unexecuted)]:[])]}));
  for(const block of response.blocks)if(block.image_path!==undefined)
    output.write(JSON.stringify({kind:'image',path:block.image_path}));
  await publish(path('ack'),{id:response.id});
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  await runWorkerAction(process.argv[2], JSON.parse(process.argv[3]), {
    write: value => process.stdout.write(value+'\n')
  });
}
