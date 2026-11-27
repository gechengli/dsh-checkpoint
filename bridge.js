import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
export function run(args, options={}) {
  const cmd = process.platform === 'win32' ? 'py' : 'python3'
  const script = fileURLToPath(new URL('./checkpoint.py', import.meta.url))
  return new Promise((resolve,reject)=>{
    const child = spawn(cmd,[...(cmd==='py'?['-3']:[]),script,...args],{stdio:'inherit',...options})
    child.once('error',reject)
    child.once('close',code=>code===0?resolve():reject(Error('checkpoint exited '+code)))
  })
}
