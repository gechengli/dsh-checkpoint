import {run} from './bridge.js'
export const name='dsh-checkpoint'
export const inject=['workingDirectory']
export function apply(ctx) {
  ctx.on('agent/pre-step',async ({agent,messages,turn,step,signal},next)=>{
    if(step===1) {
      const cwd=await ctx.workingDirectory.ensure(agent,signal)
      if(!cwd) throw Error('Missing session working directory')
      const text=messages.filter(m=>m.source?.kind==='user').flatMap(m=>typeof m.content==='string'?[m.content]:
        (m.content??[]).filter(b=>b.type==='text').map(b=>b.text)).join(' ')
      await run(['capture','--session',agent.sessionId,'--turn',String(turn),'--summary='+Array.from(text).slice(0,100).join('')],{cwd,signal})
    }
    return next()
  },true)
}
