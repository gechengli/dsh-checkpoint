#!/usr/bin/env node
import {run} from './bridge.js'
run(process.argv.slice(2)).catch(e=>{console.error(e.message); process.exitCode=1})
