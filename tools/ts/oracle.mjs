// Describe files as TypeScript 7.1 parses them, in the form `sts` prints.
//   TS_API=PACKAGE node oracle.mjs hash LIST PART PARTS WORKDIR
//   TS_API=PACKAGE node oracle.mjs tree FILE WORKDIR
// PACKAGE is an unpacked typescript npm package. See apps/ts/README.md.
import {pathToFileURL} from 'node:url'
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs'
import path from 'node:path'
const lib=process.env.TS_API
const {API}=await import(pathToFileURL(path.join(lib,'dist/api/sync/api.js')))
const {SyntaxKind:K}=await import(pathToFileURL(path.join(lib,'dist/enums/syntaxKind.enum.js')))
const mode=process.argv[2]
const all=mode==='tree'?[path.resolve(process.argv[3])]:readFileSync(process.argv[3],'utf8').split('\n').filter(Boolean)
const work=mode==='tree'?process.argv[4]:path.join(process.argv[6],'part'+process.argv[4])
const files=mode==='tree'?all:all.filter((_,i)=>i%+process.argv[5]===+process.argv[4])
mkdirSync(work,{recursive:true})
const config=path.resolve(work,'tsconfig.json')
writeFileSync(config,JSON.stringify({compilerOptions:{noLib:true,noResolve:true,types:[],moduleDetection:'legacy',jsx:'preserve'},files}))
// The binder adds these to the parser's flags.
const BOUND=64|256|512|(1<<17)|(1<<18)|(1<<27)
const TEXT=new Set(['Identifier','PrivateIdentifier','StringLiteral','NumericLiteral','BigIntLiteral','RegularExpressionLiteral','NoSubstitutionTemplateLiteral','TemplateHead','TemplateMiddle','TemplateTail','JsxText'].map(n=>K[n]))
const bytes=s=>{const o=[];for(const ch of s){const c=ch.codePointAt(0)
 if(c<128)o.push(c);else if(c<2048)o.push(192|c>>6,128|c&63);else if(c<65536)o.push(224|c>>12,128|c>>6&63,128|c&63);else o.push(240|c>>18,128|c>>12&63,128|c>>6&63,128|c&63)}return o}
const mix=(h,x)=>(Math.imul(h,16777619)+(x>>>0))>>>0
const api=new API({cwd:work})
const project=api.createSnapshot({openProjects:[config]}).getProjects()[0]
// The npm client drops a byte order mark at the start of a text. Put it back.
const textOf=(n,src)=>{const t=n.text;const q=/^\s*["'`](?:\uFEFF|\\u\{?FEFF)/i.exec(src.slice(n.pos,n.end));return q&&!t.startsWith('\uFEFF')?'\uFEFF'+t:t}
const flags=n=>(n.flags&~(BOUND|(n.kind===K.Identifier?0:128)))>>>0
for(const f of files){
 const file=project.program.getSourceFile(f)
 if(!file){console.log('missing',f);continue}
 const src=readFileSync(f,'utf8').replace(/^\uFEFF/,'')
 const at=new Uint32Array(src.length+2)
 let b=0
 for(let i=0;i<src.length;i++){at[i]=b;const c=src.charCodeAt(i);b+=c<128?1:c<2048?2:c>=0xd800&&c<0xe000?2:3}
 at[src.length]=b;at[src.length+1]=b+1
 // Two errors that differ only in the words filled into the message count once.
 const errors=[...new Set(project.program.getSyntacticDiagnostics(f).map(d=>[d.code,at[d.pos],at[d.end]].join(' ')))].map(e=>e.split(' ').map(Number))
 const kids=n=>{const o=[];n.forEachChild(c=>{o.push(c)});return o}
 if(mode==='tree'){
  const show=(n,d)=>{console.log(' '.repeat(d)+[n.kind,at[n.pos],at[n.end],flags(n),TEXT.has(n.kind)?textOf(n,src):''].join(' '));for(const c of kids(n))show(c,d+1)}
  show(file,0);for(const e of errors)console.log('error',...e)
 }else{
  const fold=(n,h)=>{h=mix(mix(mix(mix(h,n.kind),at[n.pos]),at[n.end]),flags(n));const t=TEXT.has(n.kind)?bytes(textOf(n,src)):[];h=mix(h,t.length);for(const x of t)h=mix(h,x);for(const c of kids(n))h=fold(c,h);return mix(h,1)}
  let e=0;for(const [c,s,t] of errors)e=(e+mix(mix(mix(2166136261,c),s),t))>>>0
  console.log(fold(file,2166136261),e,f)
 }
}
api.close?.()
process.exit(0)
