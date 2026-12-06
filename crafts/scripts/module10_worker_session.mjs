/** One persistent paper adapter, one outstanding operation, program-owned framing. */
import { spawn, execFile } from 'node:child_process';
import { dirname } from 'node:path';
import { createInterface } from 'node:readline';
import { readFile } from 'node:fs/promises';

// JSON Pointer locates validation errors only; scientific updates use object IDs.
export const pointer = (...parts) => '/' + parts.map(part => String(part).replace(/~/g,'~0').replace(/\//g,'~1')).join('/');
export function pointerParts(path) {
  if (typeof path !== 'string' || !path.startsWith('/') || /~(?![01])/.test(path))
    throw inputFailure([{json_pointer:'/', machine_reason:'invalid JSON Pointer', actual:path}]);
  return path.slice(1).split('/').map(part => part.replace(/~1/g,'/').replace(/~0/g,'~'));
}
const childPointer = (path, part) => path + pointer(part);

/** Shape errors name the exact input unit; scientific admissibility stays in Python. */
export function inputErrors(schema, value, path = '') {
  const actual = value === null ? 'null' : Array.isArray(value) ? 'array' : typeof value;
  if (schema.oneOf || schema.anyOf) {
    const options = [];
    for (const shape of (schema.oneOf ?? schema.anyOf)) {
      const errors = inputErrors(shape, value, path);
      if (!errors.length) return [];
      options.push({shape, errors});
    }
    const matches = ({shape}) => (!shape.type || (shape.type === 'integer' ? Number.isInteger(value) : shape.type === actual))
      && (!Object.hasOwn(shape,'const') || shape.const === value)
      && Object.entries(shape.properties ?? {}).every(([key,field]) =>
        !Object.hasOwn(field,'const') || value?.[key] === field.const);
    const applicable = options.filter(matches);
    return (applicable.length ? applicable : options).sort((a,b) => a.errors.length - b.errors.length)[0].errors;
  }
  const error = expected => [{json_pointer: path || '/', machine_reason: 'invalid input shape', expected, actual}];
  if (Object.hasOwn(schema, 'const') && schema.const !== value) return error(JSON.stringify(schema.const));
  if (schema.enum && !schema.enum.includes(value)) return error(schema.enum);
  const type = schema.type;
  if (type && (type === 'integer' ? !Number.isInteger(value) : type !== actual)) return error(type);
  if (schema.minimum !== undefined && value < schema.minimum) return error(`>= ${schema.minimum}`);
  if (schema.minLength !== undefined && value.length < schema.minLength) return error(`length >= ${schema.minLength}`);
  if (schema.pattern && !new RegExp(schema.pattern).test(value)) return error(schema.pattern);
  if (type === 'array') {
    if (value.length < (schema.minItems ?? 0)) return error(`items >= ${schema.minItems}`);
    return schema.items ? value.flatMap((item, i) => inputErrors(schema.items, item, childPointer(path,i))) : [];
  }
  if (type !== 'object') return [];
  const required = [...(schema.required ?? [])];
  if (schema.if && Object.entries(schema.if.properties).every(([key, shape]) => !inputErrors(shape, value[key]).length))
    required.push(...(schema.then.required ?? []));
  return [...required.filter(k => !Object.hasOwn(value, k)).map(k => ({
    json_pointer: childPointer(path,k), machine_reason: 'required field missing', expected: schema.properties[k].type ?? 'declared value', actual: 'missing'})),
    ...Object.entries(value).flatMap(([key,item]) => schema.properties[key]
      ? inputErrors(schema.properties[key], item, childPointer(path,key))
      : schema.additionalProperties === false ? [{json_pointer: childPointer(path,key), machine_reason: 'unknown field', expected: Object.keys(schema.properties), actual: key}] : [])];
}

function inputFailure(errors, saved = []) {
  return Object.assign(new Error(errors.map(row => `${row.json_pointer}: ${row.machine_reason}`).join('; ')), {fieldErrors: errors, saved});
}

/** One scientific draft per assignment. IDs survive all local corrections. */
export function readingSession(actions) {
  const state = {finding:{}, row:{}};
  const sources = new Map(), errors = new Map();
  let nextFinding=1, nextRow=1, lastSnapshot, correctionPending=false, localFindings=new Map();
  const findingSchema=actions.read.unit_schemas.findings;
  const rowSchema=actions.read.unit_schemas.source_row;
  const headerSchema={...findingSchema, properties:Object.fromEntries(Object.entries(findingSchema.properties).filter(([k])=>k!=='source_rows')),
    required:findingSchema.required.filter(k=>k!=='source_rows')};
  const object=value=>value!==null && typeof value==='object' && !Array.isArray(value);
  const check=(key,schema,value,extra=[])=>{
    const found=[...extra,...inputErrors(schema,value,key)];
    if(found.length) errors.set(key,found); else errors.delete(key);
  };
  const receipt=row=>({row,...(object(state.row[row]) ? {source_ref:state.row[row].source_ref,line:state.row[row].line}: {})});
  function removeRow(row) {
    delete state.row[row]; errors.delete(`/row/${row}`);
    for(const [id,refs] of sources) sources.set(id,refs.filter(ref=>ref!==row));
  }
  function removeFinding(id) {
    for(const row of sources.get(id)??[]) removeRow(row);
    delete state.finding[id]; sources.delete(id);
    for(const key of errors.keys())if(key===`/finding/${id}`||key.startsWith(`/finding/${id}/`))errors.delete(key);
    if(Array.isArray(state.analysis))state.analysis=state.analysis.map(block=>Array.isArray(block?.findings)
      ? {...block,findings:block.findings.filter(ref=>ref!==Number(id))}:block);
  }
  function merge(schema,old,value,path,omit=[]) {
    if(!object(value)) return {value,extra:[]};
    const extra=Object.keys(value).filter(k=>!omit.includes(k)&&!Object.hasOwn(schema.properties,k)).map(k=>({
      json_pointer:path+'/'+k,machine_reason:'unknown field',expected:Object.keys(schema.properties),actual:k}));
    return {value:{...(object(old)?old:{}),...structuredClone(Object.fromEntries(Object.entries(value).filter(([k])=>Object.hasOwn(schema.properties,k))))},extra};
  }
  const api={
    get analysis(){return state.analysis;},
    get correctionPending(){return correctionPending;},
    resolveFinding(ref){return localFindings.get(ref)??ref;},
    reject(){correctionPending=true;},
    references(){return [...sources].map(([finding,rows])=>({finding,rows:rows.map(receipt)}));},
    restoreInput(){
      const {finding,row,...metadata}=state;
      return structuredClone({...metadata,findings:Object.entries(finding).map(([id,value])=>({
        ...(object(value)?value:{}),finding:Number(id),
        source_rows:(sources.get(Number(id))??[]).map(ref=>({...row[ref],row:ref}))}))});
    },
    requiredFields(){
      return ['summary',...(Object.keys(state.finding).length || state.unresolved?.length ? ['analysis']:['outcome'])];
    },
    save(data={}) {
      correctionPending=true;
      const saved=[], topErrors=inputErrors({...actions.read.schema,properties:Object.fromEntries(Object.keys(actions.read.schema.properties).map(k=>[k,k==='findings'?{type:'array'}:k==='delete'?actions.read.schema.properties.delete:{}]))},data);
      if(!object(data)) throw inputFailure(topErrors);
      if(object(data.delete)) {
        if(Array.isArray(data.delete.findings)) for(const id of data.delete.findings) {
          if(Object.hasOwn(state.finding,id)) {removeFinding(id); saved.push({finding:id,deleted:true});}
          else topErrors.push({json_pointer:'/delete/findings',machine_reason:'unknown finding',actual:id});
        }
        if(Array.isArray(data.delete.rows)) for(const id of data.delete.rows) {
          if(Object.hasOwn(state.row,id)) {removeRow(id); saved.push({row:id,deleted:true});}
          else topErrors.push({json_pointer:'/delete/rows',machine_reason:'unknown row',actual:id});
        }
      }
      const local=new Map();
      localFindings=local;
      if(Array.isArray(data.findings)) for(const [index,item] of data.findings.entries()) {
        const id=object(item)&&Object.hasOwn(item,'finding')?item.finding:nextFinding++;
        if(object(item)&&Object.hasOwn(item,'finding')&&!Object.hasOwn(state.finding,id)) {
          topErrors.push({json_pointer:`/findings/${index}/finding`,machine_reason:'unknown finding',actual:id});continue;
        }
        local.set(`/findings/${index}`,id);
        const path=`/finding/${id}`, merged=merge(headerSchema,state.finding[id],item,path,['finding','source_rows']);
        state.finding[id]=merged.value; sources.set(id,sources.get(id)??[]);
        check(path,headerSchema,merged.value,merged.extra);
        if(object(item)&&Object.hasOwn(item,'source_rows')) {
          const refs=sources.get(id);
          if(!Array.isArray(item.source_rows)) errors.set(path+'/source_rows',inputErrors({type:'array'},item.source_rows,path+'/source_rows'));
          else {
            errors.delete(path+'/source_rows');
            for(const [ri,value] of item.source_rows.entries()) {
              let row=object(value)&&Object.hasOwn(value,'row')?value.row:null;
              if(row!==null&&!refs.includes(row)) {topErrors.push({json_pointer:`/findings/${index}/source_rows/${ri}/row`,machine_reason:'row does not belong to this finding',actual:row});continue;}
              if(row===null) {
                // Same position and facts reuse its reference; equal values at different positions do not.
                row=refs.find(ref=>JSON.stringify(state.row[ref])===JSON.stringify(value));
                if(row===undefined) {row=nextRow++;refs.push(row);}
              }
              const rp=`/row/${row}`, update=merge(rowSchema,state.row[row],value,rp,['row']);
              state.row[row]=update.value;check(rp,rowSchema,update.value,update.extra);
            }
          }
        }
        saved.push({finding:id,rows:sources.get(id).map(receipt)});
      }
      if(Object.hasOwn(data,'outcome')) {
        const invalid=inputErrors(actions.read.schema.properties.outcome,data.outcome,'/outcome');
        if(invalid.length) topErrors.push(...invalid);
        else state.outcome=data.outcome;
      }
      for(const key of ['summary','analysis','unresolved']) if(Object.hasOwn(data,key)) {
        state[key]=structuredClone(data[key]);
        check('/'+key,actions.read.schema.properties[key],state[key]);
      }
      if(Array.isArray(state.analysis)) state.analysis=state.analysis.map(block=>object(block)&&Array.isArray(block.findings)
        ? {...block,findings:block.findings.map(ref=>local.get(ref)??ref)}:block);
      for(const id of Object.keys(state.finding)) {
        const key=`/finding/${id}/source_rows`;
        if(!(sources.get(Number(id))??[]).length) errors.set(key,[{json_pointer:key,machine_reason:'at least one source row required'}]);
        else if(!errors.get(key)?.some(e=>e.machine_reason==='invalid input shape')) errors.delete(key);
      }
      for(const key of api.requiredFields()) if(!Object.hasOwn(state,key)) topErrors.push({json_pointer:'/'+key,machine_reason:'required for completed reading'});
      if(api.requiredFields().includes("analysis") && Array.isArray(state.analysis) && !state.analysis.length)
        topErrors.push({json_pointer:"/analysis",machine_reason:"saved claims require a nonempty scientific analysis"});
      const found=[...topErrors,...[...errors.values()].flat()];
      if(found.length) throw inputFailure(found,saved);
      correctionPending=false;return saved;
    },
    snapshot() {
      const {finding:findings,row:rows,...metadata}=state;
      const particle=value=>!object(value)?value:{subscript:null,excitation:null,starred:false,prime:false,...value};
      const operand=v=>({...v,...(Object.hasOwn(v,'parent')?{parent:particle(v.parent)}:{}),...(Array.isArray(v.daughters)?{daughters:v.daughters.map(particle)}:{})});
      const lhs=value=>!object(value)?value:{...value,...Object.fromEntries(['decay','denominator'].filter(k=>object(value[k])).map(k=>[k,operand(value[k])])),
        ...(Array.isArray(value.secondary_decays)?{secondary_decays:value.secondary_decays.map(operand)}:{})};
      lastSnapshot={...structuredClone(metadata),results:Object.entries(findings).map(([ref,header])=>({
        ...(object(header)?header:{}),source_lhs:lhs(header?.source_lhs),finding:Number(ref),source_rows:(sources.get(Number(ref))??[]).map(row=>{
          const {source_ref,...value}=object(rows[row])?rows[row]:{};return {...value,row,source_ref};})})),
        unresolved:Array.isArray(state.unresolved)?state.unresolved.map(({source_ref,...issue})=>({...issue,source_ref:source_ref})):state.unresolved??[]};
      if(lastSnapshot.results.length||lastSnapshot.unresolved?.length) lastSnapshot.outcome='claims_present';
      else if(['no_current_occurrence','no_relevant_occurrence'].includes(lastSnapshot.outcome)) lastSnapshot={outcome:lastSnapshot.outcome,summary:lastSnapshot.summary};
      return lastSnapshot;
    },
    locate(path) {
      const parts=pointerParts(path);if(parts[0]!=='reading')return path;parts.shift();
      if(parts[0]==='results'&&parts.length===1)return '/findings';
      if(parts[0]==='results') {
        const finding=lastSnapshot.results[Number(parts[1])];
        if(parts[2]==='source_rows'&&parts.length>=4)parts.splice(0,4,'row',finding.source_rows[Number(parts[3])].row);
        else parts.splice(0,2,'finding',finding.finding);
      }
      
      return pointer(...parts);
    },
  };
  return api;
}

/** Assignment-owned identities; scientific objects keep their original schema. */
export function interfaceSession() {
  const groups=new Map(), representations=new Map(), origins=new Map(), samples=new Map(), ownership=new Map(), metadata={};
  let nextGroup=1, nextRepresentation=1, projection=[];
  const object=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
  function applyOwnership() {
    for(const [group,ids] of groups) {
      const decided=ids.map(id=>representations.get(id).science.finding)
        .filter(finding=>ownership.has(finding)).map(finding=>ownership.get(finding));
      if(!decided.length)continue;
      const identity=value=>JSON.stringify([value.kind,value.publication??null]);
      if(decided.some(value=>identity(value)!==identity(decided[0])))
        throw inputFailure([{json_pointer:pointer('group',group),machine_reason:'group combines different main-decided measurement origins'}]);
      origins.set(group,{...structuredClone(decided[0]),source_refs:[...new Set(decided.flatMap(value=>value.source_refs))]});
    }
  }
  function snapshot() {
    applyOwnership();
    projection=[...groups].map(([group,ids])=>({group,representations:[...ids]}));
    return {...structuredClone(metadata),source_estimate_groups:projection.map(row=>({
      ...(origins.has(row.group)?{origin:structuredClone(origins.get(row.group))}:{}),
      ...(samples.has(row.group)?{sample_identity:structuredClone(samples.get(row.group))}:{}),
      representations:row.representations.map(id=>structuredClone(representations.get(id).science))}))};
  }
  const api={
    applyInterpretations(interpretations) {
      for(const decision of interpretations)
        for(const {finding,origin} of decision.measurement_origins??[])
          ownership.set(finding,structuredClone(origin));
      // Apply after the Interface has corrected groups, when snapshot submits them.
    },
    references(){return [...groups].map(([group,ids])=>({group,representations:[...ids]}));},
    restoreInput(){return structuredClone({...metadata,source_estimate_groups:[...groups].map(([group,ids])=>({
      group,...(origins.has(group)?{origin:origins.get(group)}:{}),
      ...(samples.has(group)?{sample_identity:samples.get(group)}:{}),
      representations:ids.map(representation=>({...representations.get(representation).science,representation}))}))});},
    locate(path) {
      const parts=pointerParts(path);
      if(parts[0]!=='source_estimate_groups'||parts.length<2)return path;
      const group=projection[Number(parts[1])];if(!group)return path;
      if(parts[2]==='representations'&&parts.length>=4) {
        const id=group.representations[Number(parts[3])];
        if(id!==undefined)return pointer('representation',id,...parts.slice(4));
      }
      return pointer('group',group.group,...parts.slice(2));
    },
    save(data) {
      const saved=[],invalid=[];
      const error=(path,reason,actual)=>invalid.push({json_pointer:path,machine_reason:reason,
        ...(actual===undefined?{}:{actual})});
      if(!object(data))throw inputFailure([{json_pointer:'/',machine_reason:'expected scientific object'}]);
      const allowed=['source_estimate_groups','issue_decisions','source_definitions','summary','delete'];
      for(const key of Object.keys(data))if(!allowed.includes(key))error(pointer(key),'unknown field');
      for(const key of ['source_estimate_groups','issue_decisions','source_definitions'])
        if(Object.hasOwn(data,key)&&!Array.isArray(data[key]))error(pointer(key),'expected array');

      // A conflicting identity has no ordering-dependent move/delete side effect.
      const uses=new Map(), claim=id=>uses.set(id,(uses.get(id)??0)+1);
      const items=Array.isArray(data.source_estimate_groups)?data.source_estimate_groups:[];
      for(const item of items)if(Array.isArray(item?.representations))
        for(const rep of item.representations)if(object(rep)&&Object.hasOwn(rep,'representation'))claim(rep.representation);
      const deletions=Array.isArray(data.delete?.representations)?data.delete.representations:[];
      deletions.forEach(claim);
      function existing(id,path) {
        if(!Number.isInteger(id)||!representations.has(id)){error(path,'unknown saved representation',id);return false;}
        if(uses.get(id)>1){error(path,'representation repeated in this input',id);return false;}
        return true;
      }
      for(const [i,item] of items.entries()) {
        const at=pointer('source_estimate_groups',i);
        if(!object(item)){error(at,'expected group object');continue;}
        for(const key of Object.keys(item))if(!['group','representations','origin','sample_identity'].includes(key))error(at+pointer(key),'unknown field');
        let group=item.group;
        if(Object.hasOwn(item,'group')&&(!Number.isInteger(group)||!groups.has(group))) {
          error(at+'/group','unknown saved group; omit group to create',group);continue;
        }
        if(!Array.isArray(item.representations)||!item.representations.length) {
          error(at+'/representations','expected nonempty representations array');continue;
        }
        for(const [j,rep] of item.representations.entries()) {
          const path=at+pointer('representations',j);
          if(!object(rep)){error(path,'expected representation object');continue;}
          const supplied=Object.hasOwn(rep,'representation'),id=supplied?rep.representation:nextRepresentation;
          if(supplied&&!existing(id,path+'/representation'))continue;
          if(group===undefined){group=nextGroup++;groups.set(group,[]);}
          if(Object.hasOwn(item,'origin'))origins.set(group,structuredClone(item.origin));
          if(Object.hasOwn(item,'sample_identity'))samples.set(group,structuredClone(item.sample_identity));
          const {representation,...science}=rep, old=representations.get(id);
          if(!supplied){nextRepresentation++;groups.get(group).push(id);}
          else if(old.group!==group) {
            groups.set(old.group,groups.get(old.group).filter(ref=>ref!==id));
            groups.get(group).push(id);
          }
          representations.set(id,{group,science:supplied&&!Object.keys(science).length?old.science:structuredClone(science)});
          saved.push({input_path:path,group,representation:id,
            ...(representations.get(id).science.finding!==undefined?{finding:representations.get(id).science.finding}:{})});
        }
      }
      if(Object.hasOwn(data,'delete')) {
        if(!object(data.delete))error('/delete','expected object');
        else {
          for(const key of Object.keys(data.delete))if(key!=='representations')error(pointer('delete',key),'unknown field');
          if(!Array.isArray(data.delete.representations))error('/delete/representations','expected array');
          for(const [i,id] of deletions.entries())if(existing(id,pointer('delete','representations',i))) {
            const {group}=representations.get(id);representations.delete(id);
            groups.set(group,groups.get(group).filter(ref=>ref!==id));
            saved.push({representation:id,deleted:true});
          }
        }
      }
      for(const [group,ids] of groups)if(!ids.length){groups.delete(group);origins.delete(group);samples.delete(group);}
      for(const key of ['issue_decisions','source_definitions'])if(Array.isArray(data[key])) {
        const identity=key==='issue_decisions'?'reading_issue':'row';metadata[key]??=[];
        for(const unit of data[key]) {
          const index=metadata[key].findIndex(old=>old?.[identity]!==undefined&&old[identity]===unit?.[identity]);
          if(index<0)metadata[key].push(structuredClone(unit));else metadata[key][index]=structuredClone(unit);
        }
      }
      if(Object.hasOwn(data,'summary'))metadata.summary=structuredClone(data.summary);
      if(invalid.length)throw inputFailure(invalid,saved);
      const submission=snapshot();
      return {submission,draft_references:projection.map(row=>row.representations),saved};
    },
  };
  return api;
}

export async function readOriginalSegments(documents, pageOffset=0) {
  return (await Promise.all(documents.map(async document =>
    (await readFile(document.local_source_text_jsonl_path, 'utf8')).trimEnd().split('\n').map(JSON.parse)
  ))).flat().map((row, index) => ({
    source_ref:pageOffset + index + 1, document_id:row.document_id, segment_number:row.segment_number, source_position:row.source_position, source_locator:row.source_locator, text:row.text,
  }));
}

function textBytes(text) {return Buffer.byteLength(JSON.stringify({text}),'utf8');}

function textPieces(text, limit=48000) {
  const pieces=[];
  while(textBytes(text)>limit) {
    let low=0,high=text.length;
    while(low<high) {
      const mid=Math.ceil((low+high)/2);
      if(textBytes(text.slice(0,mid))<=limit)low=mid;else high=mid-1;
    }
    // Keep Unicode code points intact at a transport boundary.
    if(/[\uD800-\uDBFF]/.test(text[low-1]))low--;
    pieces.push(text.slice(0,low));text=text.slice(low);
  }
  pieces.push(text);return pieces;
}

export function originalSourceBlocks({text,...identity}) {
  const lines=text.split('\n'), blocks=[];
  let rows=[],size=0;
  const flush=final=>{
    const first=rows[0],last=rows.at(-1);
    blocks.push(`Original source segment ${JSON.stringify({...identity,line_count:lines.length,
      line_start:first.line,line_end:last.line,
      first_line_character_start:first.offset,last_line_character_end:last.offset+[...last.text].length,
      segment_complete:final})}\n${rows.map(row=>`${row.line}|${row.text}`).join('\n')}\n${final?'End original source_ref':'Continue original source_ref'} ${identity.source_ref}`);
    rows=[];size=0;
  };
  for(const [i,line] of lines.entries()) {
    let offset=0;
    // Rows stay below the Read tool's line limit; continuation rows keep their line number.
    for(const part of textPieces(line, 1800)) {
      const bytes=textBytes(`${i+1}|${part}\n`);
      if(rows.length&&size+bytes>50000)flush(false);
      rows.push({line:i+1,offset,text:part});size+=bytes;offset+=[...part].length;
    }
  }
  flush(true);return blocks;
}

export function workerResponseBlocks(result) {
  const {pages, guide, context, documents, visuals, ...state} = result;
  // One field per line: every delivered block is readable line by line.
  const block = value => JSON.stringify(value, null, 1);
  return [block(state), ...(guide ? [block({guide})] : []),
    ...(context ? [block({context})] : []), ...(documents ? [block({documents, ...(visuals?{visuals}:{})})] : []),
    ...(pages ?? []).flatMap(originalSourceBlocks)];
}

export function schemaDeclaration(schema) {
  const definitions = [], names = new Map(), used = new Map();
  const labels = {findings:'Finding',source_lhs:'ReaderSourceLHS',source_rows:'SourceRow',
    analysis:'Analysis',basis:'Basis',representations:'InterfaceRepresentation',
    numeric_forms:'NumericForm',source_estimate_groups:'SourceEstimate',
    unresolved:'Unresolved',queries:'Query',errors:'Uncertainty',choices:'Choice'};
  const title = value => value.replace(/(?:^|_)([a-z])/g,(_,letter)=>letter.toUpperCase());
  function render(node, hint='WorkerAction') {
    const {title:explicitTitle, description, properties, required=[], items, anyOf, oneOf, type, enum:values, const:constant, ...constraints} = node;
    const structural = properties || anyOf || oneOf || (values?.length > 8);
    const key = JSON.stringify(node);
    if (structural && names.has(key)) return names.get(key);
    let name, slot;
    if (structural) {
      const base = explicitTitle ?? (properties?.action?.const ? title(properties.action.const) : hint);
      const ordinal = (used.get(base)??0)+1; used.set(base,ordinal);
      name = base+(ordinal===1?'':ordinal); names.set(key,name);
      slot = definitions.length; definitions.push('');
    }
    let shape;
    if (properties) {
      shape = `{ ${Object.entries(properties).map(([field,value]) =>
        `${JSON.stringify(field)}${required.includes(field)?'':'?'}: ${render(value,labels[field]??title(field))}`).join('; ')} }`;
      if (anyOf || oneOf) shape += ' & ('+(anyOf??oneOf).map((value,index)=>render(value,hint+'Constraint'+(index+1))).join(' | ')+')';
    } else if (anyOf || oneOf) shape = (anyOf??oneOf).map((value,index)=>render(value,hint+'Variant'+(index+1))).join(' | ');
    else if (items) shape = `Array<${render(items,hint)}>`;
    else if (Object.hasOwn(node,'const')) shape = JSON.stringify(constant);
    else if (values) shape = values.map(value=>JSON.stringify(value)).join(' | ');
    else shape = type === 'integer' ? 'number /* integer */' : type??'unknown';
    const notes = [description, Object.keys(constraints).length ? JSON.stringify(constraints) : null].filter(Boolean);
    if (notes.length) shape += ` /* ${notes.join(' ').replaceAll('*/','* /')} */`;
    if (!name) return shape;
    definitions[slot] = `type ${name} = ${shape};`;
    return name;
  }
  const root = render(schema);
  return `Scientific input: ${root}\n${definitions.join('\n')}`;
}
/** The formal run owns this session and its adapter, independently of any portal. */
export function createWorkerSession(record, startup) {
  const {role, worker_id, adapter} = record;
  const actions = startup.worker_actions[role];
  return {client: startPaperWorker({...startup.worker_options, actions, adapter, workerId:worker_id, host:startup.host,
    ...(role === 'interface' ? {runId:startup.runtime.run_id} : {})}),
    actions, declaration:null, blocks:null, cursor:0};
}

export async function advanceSession(session, method, data, operationId, assignmentId) {
  if(session.blocks && (method!=='receive'||data?.restore))
    return {blocks:[{text:JSON.stringify({operation_id:operationId,executed:false,
      message:'The previous reply is still being delivered. This new input was not executed.'})}],more:true,
      boundary:{executed:false,unexecuted_operation_id:operationId}};
  if(!session.blocks) {
    const result=await session.client.act(method,data,assignmentId);
    session.boundary={reply_operation_id:operationId,...Object.fromEntries(
      ['assignment_id','next_action','input_type','required_fields','pages_available','restored','completion_state','executed']
        .filter(key=>Object.hasOwn(result,key)).map(key=>[key,result[key]]))};
    if(result.next_action==='run_complete')await session.client.closed;
    const [header,...blocks]=workerResponseBlocks(result);
    session.pendingDeclaration=workerInputDeclaration(session.actions,result.next_action);
    const declaration=session.pendingDeclaration;
    session.blocks=[{text:header},...(declaration&&(declaration!==session.declaration||result.restored)?[{text:declaration}]:[]),...blocks.map(text=>({text})),
      ...(result.visuals?result.documents.flatMap(document=>document.pages.filter(page=>page.image_path).map(page=>({image_path:page.image_path}))):[])];
    session.blocks=session.blocks.flatMap(block=>{
      if(block.text===undefined)return [block];
      const parts=textPieces(block.text,56000);
      return parts.map((text,i)=>({text:parts.length===1?text:`Text continuation ${i+1}/${parts.length}\n${text}`}));
    });
  }
  const delivery=[];
  let deliveryBytes=Buffer.byteLength(JSON.stringify({content:[]}), 'utf8');
  while(session.cursor<session.blocks.length) {
    const block=session.blocks[session.cursor];
    const encoded=block.text!==undefined?{type:'text',text:block.text}:{type:'image'};
    const additionalBytes=Buffer.byteLength(JSON.stringify(encoded),'utf8')+(delivery.length?1:0);
    if(delivery.length && deliveryBytes+additionalBytes>60000)break;
    delivery.push(block); deliveryBytes+=additionalBytes; session.cursor++;
  }
  session.awaitingDelivery=true;
  const more=session.cursor<session.blocks.length;
  return {blocks:delivery,more,...(!more?{boundary:session.boundary}: {})};
}

export function acknowledgeDelivery(session) {
  if(!session?.awaitingDelivery)return;
  session.awaitingDelivery=false;
  if(session.cursor===session.blocks.length) {
    session.client.delivered();session.blocks=null;session.cursor=0;session.declaration=session.pendingDeclaration;
  }
}

export function currentActionContract(actions, {next_action='read',pages_available=false}={}) {
  return Object.fromEntries([next_action,...(next_action==='read'&&pages_available?['pages']:[]),
    ...(next_action!=='run_complete'?['transfer']:[])].filter(name=>actions[name]).map(name=>[name,{...actions[name],action:name,
      stage:name==='read'?'final':name==='submit'?'interface':name}]));
}

export function readingCatalog(catalog) {
  return catalog.map(({decays,...group}) => {
    const parents = [];
    for (const [id,parent,daughters] of decays) {
      if (parents.at(-1)?.parent !== parent) parents.push({parent,decays:[]});
      parents.at(-1).decays.push([id,daughters]);
    }
    return {...group,parents};
  });
}

export function workerInputDeclaration(actions, action) {
  if(!['acquire','screen','read','submit','pdg'].includes(action))return '';
  const entry=actions[action], units=entry.unit_schemas;
  const required=units ? `
New finding (omit finding): required ${units.findings.required.join(', ')}.
New source row (omit row): required ${units.source_row.required.join(', ')}.
` : '';
  return schemaDeclaration({...entry.schema,title:entry.type,description:[entry.purpose,entry.schema.description].filter(Boolean).join(' ')}) + required + (['read','submit'].includes(action) ? `
Source coordinates use the delivered source_ref and native source_position. row names a saved source reference; a table row number belongs in location.
` : '');
}

function startPaperWorker({ python, adapter, workerId, runId, cwd, runEventInbox, actions, host }) {
  const child = spawn(python, ['-u', '-B', adapter, '--worker-id', workerId, '--host', host, ...(runId ? ['--run-id', runId] : [])], {
    cwd, stdio: ['pipe', 'pipe', 'pipe'],
  });
  const messages = [];
  let wake;
  let assignmentId = null;
  let operationId = 0;
  let pending = null;
  let ended = false;
  let failure = null;
  let stderr = '';
  let actionable = null;
  let completion = null;
  let reading;
  let interfaceBatch;
  let previousAssignment = null;
  let pageRefs = new Map();
  let currentPaper = null;
  let currentEvidence = null;
  let pagesAvailable;
  function release() {
    reading = null; interfaceBatch = null;
    currentPaper = null; currentEvidence = null; pagesAvailable = undefined;
    pageRefs = new Map();
  }
  function locate(path) {
    const parts = pointerParts(path);
    if (parts[0] === 'reading') return reading?.locate(path) ?? path;
    return interfaceBatch?.locate(path) ?? path;
  }

  function feedback(value, projected=true) {
    if (Array.isArray(value)) return value.map(item=>feedback(item,projected));
    if (!value || typeof value !== 'object') return value;
    if (value.error_feedback) {
      const event = value.error_feedback;
      const detail = event.detail;
      const errors = detail.field_errors ?? detail.nonadmissions?.flatMap(unit =>
        unit.field_errors ?? [{json_pointer: unit.submission_pointer, machine_reason: unit.machine_reason}])
        ?? [{json_pointer: detail.json_pointer, machine_reason: detail.message ?? detail.machine_reason}];
      return {...value, error_feedback: {
        failure_phase: event.failure_phase,
        fields: [...new Map(errors.map(({json_pointer,...field}) => {
          const path = projected||reading?locate(json_pointer):json_pointer; return [path,{path,...field}];
        })).values()],
      }};
    }
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key,
      (projected||reading)&&['json_pointer', 'submission_pointer'].includes(key) ? locate(item)
      : (projected||reading)&&key === 'json_pointers' ? item.map(locate) : feedback(item,projected)]));
  }
  const client = {
    guide: null,
    context: null,
    async wait(waitMs = 50000) {
      const deadline = performance.now() + waitMs;
      while (true) {
        const terminalIndex = messages.findIndex(row => row.event === 'run_complete');
        if (terminalIndex >= 0) {
          const terminal = messages.splice(terminalIndex, 1)[0].result;
          completion = {next_action: 'run_complete', completion_state: terminal.completion_state};
          messages.length = 0;
          ended = true;
          assignmentId = null;
          pending = null;
          actionable = null;
          release();
          return completion;
        }
        if (failure) throw failure;
        if (ended) return completion;
        const message = messages.shift();
        if (!message) {
          if (actionable && pending === null) return actionable;
          const remaining = deadline - performance.now();
          if (remaining <= 0) return {next_action: 'wait'};
          await new Promise(resolve => {
            const timer = setTimeout(() => { wake = null; resolve(); }, remaining);
            wake = () => { clearTimeout(timer); wake = null; resolve(); };
          });
          continue;
        }
        if(message.event === 'transferred') {
          previousAssignment={assignment_id:assignmentId, ...currentPaper, transferred:true};
          assignmentId=null; pending=null; actionable=null; release(); continue;
        }
        if (message.event === 'paper' || message.event === 'pdg') {
          if (assignmentId !== null || pending !== null) {
            throw new Error('A new paper arrived before the current assignment was released.');
          }
          if (typeof message.result.assignment_id !== 'string' || !message.result.assignment_id) {
            throw new Error('Paper delivery has no assignment identity.');
          }
          assignmentId = message.result.assignment_id;
          const packet = message.result.acquisition_packet ?? message.result.candidate_packet ?? message.result.paper_document_packet ?? message.result.paper_result_packet ?? message.result.pdg_packet;
          if (packet.requested_decays) packet.requested_decays = readingCatalog(packet.requested_decays);
          const first = packet.semantic_contract !== undefined && JSON.stringify(packet.semantic_contract) !== JSON.stringify(client.guide);
          if (first) {
            client.guide = packet.semantic_contract;
            client.context = {
              mode_context: packet.mode_context,
              requested_decays: packet.requested_decays,
              component_id_vocabulary: packet.component_id_vocabulary,
            };
          }
          const updates = {};
          for (const key of ['mode_context','requested_decays','component_id_vocabulary']) {
            if (packet[key] !== undefined && JSON.stringify(client.context[key]) !== JSON.stringify(packet[key])) {
              client.context[key] = packet[key];
              if (!first) (updates.context ??= {})[key] = packet[key];
            }
          }
          currentPaper = {paper_id:packet.paper_id ?? null, mode_id:client.context.mode_context.mode_id,
            documents:(packet.documents ?? []).map(({document_id, source_metadata:source}) =>
              ({document_id, ...source}))};
          if (packet.acquisition) {
            reading=null; interfaceBatch=null; pagesAvailable=false;
            actionable={next_action:'acquire', acquisition:packet.acquisition,
              ...(first?{guide:client.guide,context:client.context}:updates)};
            currentEvidence={acquisition:packet.acquisition};
            continue;
          }
          if (packet.candidates) {
            reading=null; interfaceBatch=null; pagesAvailable=false;
            actionable={next_action:'screen', candidates:packet.candidates,
              ...(first?{guide:client.guide,context:client.context}:updates)};
            currentEvidence={candidates:packet.candidates};
            continue;
          }
          if (message.event === 'pdg') {
            actionable = {pdg:packet.pdgid, next_action:'pdg', source:packet.source,
              requested_targets:packet.requested_targets,
              ...(first ? {guide:client.guide, context:client.context} : updates)};
            currentEvidence={pdg:packet.pdgid,source:packet.source,requested_targets:packet.requested_targets};
            continue;
          }
          pagesAvailable = message.result.pages_available;
          const originalDocuments = packet.evidence_pages === undefined ? packet.documents : null;
          reading = originalDocuments ? readingSession(actions) : null;
          interfaceBatch = originalDocuments ? null : interfaceSession();
          let pageOffset = 0;
          pageRefs = new Map((originalDocuments ?? []).flatMap(document => Array.from({length:document.segment_count}, (_, i) =>
            [++pageOffset, {document_id:document.document_id, segment_number:i+1}])));
          actionable = {
            ...(first ? {guide: client.guide, context: client.context} : updates),
            ...(originalDocuments ? {next_action:'read', pages:await readOriginalSegments(originalDocuments), documents: originalDocuments.map(({document_id, segment_count, source_metadata: source}) =>
              ({document_id, segment_count, document_role: source.document_role, title: source.title,
                publication_year: source.publication_year, doi: source.doi, arxiv_id: source.arxiv_id}))}
              : {next_action:'submit', pages:packet.evidence_pages,
                 reading: {outcome:packet.outcome, summary: packet.summary, analysis: packet.analysis,
                           results: packet.results.map(finding => ({...finding, source_rows:finding.source_rows.map(row => ({...row}))})),
                           unresolved: packet.unresolved.map(({source_ref,...issue}) => ({...issue,source_ref:source_ref}))}})};
          const resume = message.result.resume;
          if (resume) {
            // Main has answered while no interface waited: continue the paper's saved draft.
            interfaceBatch.save(resume.draft);
            interfaceBatch.applyInterpretations(resume.source_interpretations);
            Object.assign(actionable, {saved_input:interfaceBatch.restoreInput(),
              source_interpretations:resume.source_interpretations});
          }
          currentEvidence=Object.fromEntries(['pages','documents','reading','saved_input','source_interpretations'].filter(key=>Object.hasOwn(actionable,key)).map(key=>[key,actionable[key]]));
          continue;
        }
        if (message.event === 'result') {
          if (pending === null || message.assignment_id !== pending.assignment_id || message.operation_id !== pending.operation_id) {
            throw new Error('The reply does not belong to the pending operation.');
          }
          const completedOperation = pending.operation;
          pending = null;
          if (message.result.terminal_written || message.result.interface_job_complete || message.result.handed_off || message.result.transferred) {
            previousAssignment = {assignment_id:assignmentId, ...currentPaper,
              status:message.result.status, analysis_outcome:message.result.analysis_outcome, terminal_written:!!message.result.terminal_written,
              interface_job_complete:!!message.result.interface_job_complete, handed_off:!!message.result.handed_off,
              transferred:!!message.result.transferred};
            assignmentId = null;
            release();
            actionable = null;
            continue;
          }
          pagesAvailable = message.result.pages_available;
          const result = feedback(message.result,completedOperation!=='input_error');
          if (result.status === 'correction_required') {
            if (completedOperation === 'finish_reading') reading.reject();
            const next = ['pages','transfer'].includes(result.origin.action) ? (actions.read?'read':'submit') : result.origin.action;
            actionable = {next_action:next,
              correction:result.error_feedback, saved:result.saved??[]};
          } else if (result.status === 'acquisition_continue') {
            actionable={next_action:'acquire', acquisition_result:result};
          } else if (result.status === 'needs_rule_update') {
            actionable = {status:result.status, draft_path:result.draft_path, message:result.message};
          } else if (result.status === 'source_interpretation_ready') {
            interfaceBatch.applyInterpretations(result.source_interpretations);
            actionable = {next_action:'submit', source_interpretations:result.source_interpretations};
          } else if (result.status === 'definitions_ready') {
            const pages=await readOriginalSegments(result.documents,result.page_offset);
            for(const {source_ref,document_id,segment_number} of pages)pageRefs.set(source_ref,{document_id,segment_number});
            const documents=result.documents.map(({document_id,segment_count,source_metadata:source})=>
              ({document_id,segment_count,...source}));
            currentPaper.documents.push(...documents);
            currentEvidence.pages.push(...pages);
            (currentEvidence.documents??=[]).push(...documents);
            currentEvidence.definition_results=result.definition_results;
            actionable={next_action:reading?'read':'submit',pages,documents,
              definition_results:result.definition_results};
          } else if (completedOperation === 'pages') {
            actionable = {next_action: 'read',
              visuals: host === 'claude'
                ? 'Open the returned PNG page images and original markup assets with the Read tool. No computer use. Then continue reading.'
                : 'Inspect the returned PDF image files or original markup assets with internal image/file tools. No computer use. Then continue reading.',
              documents: result.documents.map(({document_id, pages}) => ({document_id,
                pages: pages.map(({segment_number, ...visual}) => ({source_ref:[...pageRefs].find(([,page]) => page.document_id === document_id && page.segment_number === segment_number)?.[0], segment_number, ...visual}))}))};
          } else {
            throw new Error(`${result.error_type ?? 'unexpected_reply'}: ${result.message ?? result.status}`);
          }
          continue;
        }
        throw new Error(`Unexpected adapter event: ${message.event}`);
      }
    },
    async submit(data) {
      const {definition_requests=[],...draft}=data;
      if(definition_requests.length) {
        const invalid=inputErrors(actions.submit.schema.properties.definition_requests,definition_requests,'/definition_requests');
        if(invalid.length)throw inputFailure(invalid);
      }
      const {submission,draft_references,saved}=interfaceBatch.save(draft);
      const assignment=assignmentId;
      const result=await client.request('publish_claim',{submission,draft_references,definition_requests});
      return assignment===assignmentId?{...result,saved}:result;
    },
    async request(operation, payload) {
      if (failure) throw failure;
      if (ended) throw new Error('Module 10 run is complete');
      if (assignmentId === null) throw new Error('No paper is active; receive the current boundary.');
      if (pending !== null) throw new Error(`Operation ${pending.operation} is outstanding; receive its reply.`);
      const request = { assignment_id: assignmentId, operation_id: operationId + 1, operation, payload };
      const line = JSON.stringify(request) + '\n';
      operationId = request.operation_id;
      pending = request;
      actionable = null;
      child.stdin.write(line);
      return client.wait();
    },
  };
  function fail(error) {
    if (failure || ended || messages.some(row => row.event === 'run_complete')) return;
    failure = error;
    wake?.();
    // Report observable transport/adapter failure without an AI relay.
    const event = {event: 'adapter_failed', worker_id: workerId,
      occurred_at_utc: new Date().toISOString(), error_message: error.message};
    execFile(python, ['-B','-c',
      'import json,sys;sys.path.insert(0,sys.argv[1]);from _module10_events import publish_event;publish_event(sys.argv[2],sys.argv[3],json.loads(sys.argv[4]))',
      dirname(adapter), runEventInbox, workerId, JSON.stringify(event)], error => {
        if(error)stderr += `\nrun event publication: ${error.message}`;
      });
  }
  const closed = new Promise(resolve => child.once('close', resolve));
  child.once('error', fail);
  child.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-4096); });
  createInterface({ input: child.stdout }).on('line', line => {
    try {
      const message = JSON.parse(line);
      if (message.event === 'ready') return;
      if (message.event === 'error') { fail(new Error(`${message.error_type}: ${message.message}`)); return; }
      messages.push(message);
      wake?.();
    } catch (error) { fail(error); }
  });
  child.once('close', code => {
    if (code !== 0 || !messages.some(x => x.event === 'run_complete') && !ended) {
      fail(new Error(`Module 10 adapter exited before run completion (${code}): ${stderr}`));
    }
    wake?.();
  });
  return {
    closed,
    stop() {ended=true; completion={next_action:'worker_suspended'}; wake?.(); child.kill('SIGTERM');},
    delivered() {
      previousAssignment=null;
      if (actionable) {
        const {pages, guide, context, visuals, documents, reading, pdg, source, requested_targets, candidates, ...continuation} = actionable;
        actionable = continuation;
      }
    },
    async act(method, data, submittedAssignment) {
      let result;
      if(!['receive','submit','pages','transfer'].includes(method))throw new Error('/: unknown input method');
      const current = currentActionContract(actions,{...actionable,pages_available:pagesAvailable});
      const action = method === 'pages' ? 'pages' : method === 'transfer' ? 'transfer' : actionable?.next_action;
      const contract=current[action];
      const origin={action:action??'read',stage:contract?.stage??'reading'};
      const wrongAssignment=()=> (submittedAssignment!==undefined && submittedAssignment!==assignmentId)
        || ((method!=='receive'||data?.restore) && !submittedAssignment);
      if(method==='receive') {
        result=await client.wait();
        if(wrongAssignment())result={...result,executed:false,
          correction:{fields:[{path:'/assignment_id',machine_reason:'Use the current delivered assignment_id; this input was not executed.'}]}};
        else if(data?.restore && assignmentId!==null)result={...result,...currentEvidence,
          guide:client.guide,context:client.context,restored:true,
          saved_input:reading?.restoreInput()??interfaceBatch?.restoreInput()??null};
        else if(assignmentId!==null)result={...result,saved:reading?.references()??interfaceBatch?.references()??[]};
      } else {
      try {
        if(wrongAssignment()) {
          result={...(actionable??await client.wait()), executed:false,
            correction:{fields:[{path:'/assignment_id',machine_reason:'Use the current delivered assignment_id; this input was not executed.'}]}};
        } else if(!actionable) result={...await client.wait(),executed:false};
        else {
          if(!contract) throw inputFailure([{json_pointer:'/action',machine_reason:'operation unavailable for this role and assignment',expected:Object.keys(current)}]);
          if(!data||typeof data!=='object'||Array.isArray(data))throw inputFailure([{json_pointer:'/',machine_reason:'expected scientific input object'}]);
          if(action==='read') {
            const {definition_requests=[],...draft}=data;
            if(definition_requests.length) {
              const invalid=inputErrors(actions.read.schema.properties.definition_requests,definition_requests,'/definition_requests');
              if(invalid.length)throw inputFailure(invalid);
            }
            const saved=reading.save(draft);
            const assignment=assignmentId;
            result=await client.request('finish_reading',{...reading.snapshot(),
              definition_requests:definition_requests.map(request=>({...request,finding:reading.resolveFinding(request.finding)}))});
            if(assignment===assignmentId)result={...result,saved};
          } else if(action==='acquire') result=await client.request('acquire_original',data);
          else if(action==='screen') result=await client.request('screen_candidates',data);
          else if(action==='submit') result=await client.submit(data);
          else if(action==='pdg') result=await client.request('interpret_pdg',data);
          else if(action==='transfer')result=await client.request('transfer',data);
          else if(action==='pages') {
            const invalid=inputErrors(contract.schema,data),pages={};
            if(invalid.length)throw inputFailure(invalid);
            for(const [i,ref] of data.source_refs.entries()) {
              const page=pageRefs.get(ref);
              if(!page)throw inputFailure([{json_pointer:`/source_refs/${i}`,machine_reason:'unknown page reference',actual:ref}]);
              (pages[page.document_id]??=[]).push(page.segment_number);
            }
            result=await client.request('pages',pages);
          }
        }
      } catch (error) {
        if (failure || ended || pending !== null || assignmentId === null) throw error;
        result = await client.request('input_error', {origin, message:error.message,
          field_errors:error.fieldErrors ?? [{json_pointer:'/', machine_reason:error.message}], saved:error.saved ?? [],
          reading_draft:origin.action === 'read' && reading?.correctionPending ? reading.snapshot() : null});
      }
      }
      // Idle polling is transport work, not another model action.
      while (result.next_action === 'wait') result = await client.wait(50000);
      const next = currentActionContract(actions, {...result,
        pages_available:pagesAvailable});
      const entry = Object.values(next).find(entry=>entry.action !== 'pages') ?? Object.values(next)[0];
      result = {...result,input_type:entry?.type ?? null,
        ...(entry ? {required_fields:entry.action==='read'?reading.requiredFields():(entry.schema.required ?? [])} : {})};
      return {...(previousAssignment?{previous_assignment:previousAssignment}:{}),
        ...(currentPaper?{assignment_id:assignmentId, current_paper:currentPaper}:{}), ...result,
        ...(currentPaper && actions.pages ? {pages_available:pagesAvailable} : {})};
    },
  };
}
