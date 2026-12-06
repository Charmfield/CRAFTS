/** Claude Code worker entry: drain one input into raw frame files and print a compact boundary.
 *
 * node module10_worker_cli.mjs <record.json> '<json input>'|@<input.json> [--max-wait-ms N]
 *
 * stdout carries only `FRAME <path>`, `IMAGE <path>` and one final `BOUNDARY <json>` or
 * `TERMINAL <json>` line; the delivered texts are written unescaped to
 * <channel>/frames/<sequence>.md so a Read tool sees them as ordinary text.
 */
import {readFile,writeFile,mkdir,readdir,link,unlink} from 'node:fs/promises';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {runWorkerAction} from './module10_worker_tool.mjs';

// One frame stays a single Read call: below the 2000-line page and the usual token budget,
// and no line exceeds the Read tool's line limit.
const FRAME_BYTES=60000, FRAME_LINES=1500, LINE_BYTES=2000;
// Claude Code moves a Bash call past 180 s to the background and the worker's turn ends there,
// so one command waits less than that; an empty window returns "wait":true for another receive.
const MAX_WAIT_MS=150000;

const byteLength=text=>Buffer.byteLength(text,'utf8');

/** Fold an overlong line at its last space (or a code point) so every line stays readable. */
function fold(line) {
  const result=[];
  let rest=line;
  while(byteLength(rest)>LINE_BYTES) {
    let cut=0, size=0, space=0;
    for(const character of rest) {
      const width=byteLength(character);
      if(size+width>LINE_BYTES-1)break;
      size+=width;cut+=character.length;
      if(character===' ')space=cut;
    }
    if(space>0)cut=space;
    result.push(rest.slice(0,cut)+'\n');rest=rest.slice(cut);
  }
  result.push(rest);
  return result;
}

/** Split one text at line ends into frame-sized pieces. */
function pieces(text) {
  const result=[];
  let current='', bytes=0, lines=0;
  for(const line of text.split(/(?<=\n)/).flatMap(fold)) {
    const width=byteLength(line);
    if(current && (bytes+width>FRAME_BYTES || lines+1>FRAME_LINES)){result.push(current);current='';bytes=0;lines=0;}
    current+=line;bytes+=width;lines+=1;
  }
  if(current)result.push(current);
  return result;
}

function alive(pid) {
  try{process.kill(pid,0);return true;}catch(error){return error.code==='EPERM';}
}

/** One command per record at a time; the lock appears with its holder's pid, and a dead holder's lock is taken over. */
async function acquire(lock) {
  const temp=`${lock}.${process.pid}`;
  await writeFile(temp,String(process.pid));
  try {
    for(;;) {
      try {await link(temp,lock);return;}
      catch(error) {
        if(error.code!=='EEXIST')throw error;
        const holder=Number(await readFile(lock,'utf8').catch(()=>'0'));
        if(holder && holder!==process.pid && alive(holder))
          throw new Error(`another command for this record is still running (pid ${holder}); wait for its result instead of starting a second command`);
        await unlink(lock).catch(error=>{if(error.code!=='ENOENT')throw error;});
      }
    }
  } finally {await unlink(temp).catch(()=>{});}
}

export async function runWorkerCommand(recordPath, argument, {maxWaitMs=MAX_WAIT_MS, print=line=>process.stdout.write(line+'\n')}={}) {
  const input0=JSON.parse(argument.startsWith('@') ? await readFile(argument.slice(1),'utf8') : argument);
  const {channel}=JSON.parse(await readFile(recordPath,'utf8'));
  const frames=join(channel,'frames');
  await mkdir(frames,{recursive:true});
  const lock=join(channel,'cli.lock');
  await acquire(lock);
  try {
    let sequence=Math.max(0,...(await readdir(frames)).map(name=>/^(\d+)\.md$/.exec(name)?.[1]).filter(Boolean).map(Number));
    let frame=[], frameBytes=0, frameLines=0;
    const close=async()=>{
      if(!frame.length)return;
      const path=join(frames,String(++sequence).padStart(6,'0')+'.md');
      await writeFile(path,frame.join(''),'utf8');
      frame=[];frameBytes=0;frameLines=0;
      print(`FRAME ${path}`);
    };
    const addText=async text=>{
      // Delivered texts stay unescaped; one blank line separates texts inside a frame.
      for(const piece of pieces(text.endsWith('\n')?text:text+'\n')) {
        const bytes=byteLength(piece), lines=piece.split('\n').length-1;
        if(frame.length && (frameBytes+1+bytes>FRAME_BYTES || frameLines+1+lines>FRAME_LINES))await close();
        if(frame.length){frame.push('\n');frameBytes+=1;frameLines+=1;}
        frame.push(piece);frameBytes+=bytes;frameLines+=lines;
      }
    };
    let input=input0, boundary={}, inputNotExecuted=false;
    const deadline=Date.now()+maxWaitMs;
    for(;;) {
      const replies=[];
      await runWorkerAction(recordPath,input,{write:value=>replies.push(JSON.parse(value))},
        Math.max(0,Math.min(50000,deadline-Date.now())));
      let waiting=false, more=false;
      for(const reply of replies) {
        if(reply.kind==='image'){await close();print(`IMAGE ${reply.path}`);continue;}
        if(reply.boundary)boundary={...boundary,...reply.boundary};
        if(reply.boundary?.executed===false || reply.unexecuted?.executed===false)inputNotExecuted=true;
        if(reply.kind==='wait'){waiting=true;continue;}
        if(reply.kind==='terminal'){await close();print(`TERMINAL ${JSON.stringify(reply.boundary)}`);return 0;}
        for(const text of reply.texts)await addText(text);
        more=reply.more;
      }
      if(waiting) {
        if(inputNotExecuted)input={kind:'receive'};
        if(Date.now()<deadline)continue;
        await close();
        print(`BOUNDARY ${JSON.stringify({kind:'module10_input_boundary',wait:true,...(inputNotExecuted?{executed:false}:{})})}`);
        return 0;
      }
      if(!more) {
        await close();
        print(`BOUNDARY ${JSON.stringify({kind:'module10_input_boundary',...boundary,...(inputNotExecuted?{executed:false}:{})})}`);
        return 0;
      }
      input={kind:'receive'};
    }
  } finally {
    if(Number(await readFile(lock,'utf8').catch(()=>''))===process.pid)await unlink(lock).catch(()=>{});
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [record, argument, ...options]=process.argv.slice(2);
  let maxWaitMs=MAX_WAIT_MS;
  try {
    if(!record || argument===undefined)throw new Error("usage: node module10_worker_cli.mjs <record.json> '<json input>'|@<input.json> [--max-wait-ms N]");
    for(let i=0;i<options.length;i++) {
      if(options[i]==='--max-wait-ms' && Number.isFinite(Number(options[i+1])) && Number(options[i+1])>=0)maxWaitMs=Number(options[++i]);
      else throw new Error(`unknown option ${options[i]}`);
    }
    process.exitCode=await runWorkerCommand(record,argument,{maxWaitMs});
  } catch(error) {
    process.stdout.write(`ERROR ${error.message}\nBOUNDARY ${JSON.stringify({kind:'module10_input_boundary',transport_error:true})}\n`);
    process.exitCode=1;
  }
}
