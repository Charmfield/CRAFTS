// Function body loaded by the generated boot; inputs and host functions are parameters.
const quote = value => "'" + value.replaceAll("'", "'\\''") + "'";
const invoke = async value => {
  let result = await tools.exec_command({
    cmd: [binding.node, binding.entry, binding.record, JSON.stringify(value)].map(quote).join(' '),
    max_output_tokens: 50000, yield_time_ms: 30000
  });
  let output = result.output;
  while (result.session_id !== undefined) {
    result = await tools.write_stdin({session_id: result.session_id, chars:'', max_output_tokens:50000, yield_time_ms:30000});
    output += result.output;
  }
  return {exit_code:result.exit_code, output};
};
return (async () => {
  let pending = input, boundary = {}, inputNotExecuted = false;
  for (;;) {
    const response = await invoke(pending);
    if (response.exit_code !== 0) {
      emitText(response.output);
      return {kind:'module10_input_boundary',transport_error:true,...(inputNotExecuted?{executed:false}:{})};
    }
    let waiting = false, more = false;
    for (const line of response.output.split('\n').filter(line => line.trim())) {
      const reply = JSON.parse(line);
      if (reply.kind === 'image') emitImage((await tools.view_image({path:reply.path})).image_url);
      else {
        if (reply.boundary) boundary = {...boundary,...reply.boundary};
        if (reply.boundary?.executed === false || reply.unexecuted?.executed === false) inputNotExecuted = true;
        if (reply.kind === 'wait') waiting = true;
        else {
          for (const text of reply.texts) emitText(text);
          more = reply.more;
        }
      }
    }
    if (waiting) {
      if (inputNotExecuted) pending = {kind:'receive'};
      continue;
    }
    if (!more) return {kind:'module10_input_boundary',...boundary,...(inputNotExecuted?{executed:false}:{})};
    pending = {kind: 'receive'};
  }
})();
