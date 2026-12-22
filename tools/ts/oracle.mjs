// Describe files as TypeScript 7.1 parses or binds them, in the form `sts` prints.
//   TS_API=PACKAGE node oracle.mjs hash|hash-bind LIST PART PARTS WORKDIR
//   TS_API=PACKAGE node oracle.mjs tree|bind FILE WORKDIR
// PACKAGE is an unpacked typescript npm package. See apps/ts/README.md.
import {pathToFileURL} from 'node:url'
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs'
import path from 'node:path'
const lib=process.env.TS_API
const {API}=await import(pathToFileURL(path.join(lib,'dist/api/sync/api.js')))
const {SyntaxKind:K}=await import(pathToFileURL(path.join(lib,'dist/enums/syntaxKind.enum.js')))
const mode=process.argv[2]
const one=mode==='tree'||mode==='bind'
const binding=mode==='bind'||mode==='hash-bind'
const all=one?[path.resolve(process.argv[3])]:readFileSync(process.argv[3],'utf8').split('\n').filter(Boolean)
const work=one?process.argv[4]:path.join(process.argv[6],'part'+process.argv[4])
const files=one?all:all.filter((_,i)=>i%+process.argv[5]===+process.argv[4])
// Scripts in one project share their global names, so binding uses a project for each file.
const groups=binding?files.map(f=>[f]):[files]
const configs=groups.map((files,i)=>{
 const dir=path.resolve(work,String(i))
 mkdirSync(dir,{recursive:true})
 const config=path.join(dir,'tsconfig.json')
 writeFileSync(config,JSON.stringify({compilerOptions:{noLib:true,noResolve:true,types:[],moduleDetection:'legacy',jsx:'preserve'},files}))
 return config
})
// The binder adds these to the parser's flags.
const BOUND=64|256|512|(1<<17)|(1<<18)|(1<<27)
const TEXT=new Set(['Identifier','PrivateIdentifier','StringLiteral','NumericLiteral','BigIntLiteral','RegularExpressionLiteral','NoSubstitutionTemplateLiteral','TemplateHead','TemplateMiddle','TemplateTail','JsxText'].map(n=>K[n]))
const bytes=s=>{const o=[];for(const ch of s){const c=ch.codePointAt(0)
 if(c<128)o.push(c);else if(c<2048)o.push(192|c>>6,128|c&63);else if(c<65536)o.push(224|c>>12,128|c>>6&63,128|c&63);else o.push(240|c>>18,128|c>>12&63,128|c>>6&63,128|c&63)}return o}
const mix=(h,x)=>(Math.imul(h,16777619)+(x>>>0))>>>0
const api=new API({cwd:work})
// Declarations whose names lead to their symbols, and names that do not.
const NAMED=new Set(['VariableDeclaration','Parameter','BindingElement','FunctionDeclaration','FunctionExpression','ClassDeclaration','ClassExpression','InterfaceDeclaration','TypeAliasDeclaration','EnumDeclaration','EnumMember','ModuleDeclaration','ImportEqualsDeclaration','ImportClause','NamespaceImport','ImportSpecifier','ExportSpecifier','NamespaceExport','NamespaceExportDeclaration','TypeParameter','PropertyDeclaration','PropertySignature','MethodDeclaration','MethodSignature','GetAccessor','SetAccessor','PropertyAssignment','ShorthandPropertyAssignment','JsxAttribute'].map(n=>K[n]))
const literal=n=>n.kind===K.StringLiteral||n.kind===K.NumericLiteral||n.kind===K.NoSubstitutionTemplateLiteral||(n.kind===K.PrefixUnaryExpression&&(n.operator===K.PlusToken||n.operator===K.MinusToken)&&n.operand.kind===K.NumericLiteral)
const named=n=>NAMED.has(n.kind)&&n.name&&n.name.pos!==n.name.end&&n.name.kind!==K.ObjectBindingPattern&&n.name.kind!==K.ArrayBindingPattern&&(n.name.kind!==K.ComputedPropertyName||literal(n.name.expression))
// The npm client drops a byte order mark at the start of a text. Put it back.
const textOf=(n,src)=>{const t=n.text;const q=/^\s*["'`](?:\uFEFF|\\u\{?FEFF)/i.exec(src.slice(n.pos,n.end));return q&&!t.startsWith('\uFEFF')?'\uFEFF'+t:t}
const flags=n=>(binding?n.flags:n.flags&~(BOUND|(n.kind===K.Identifier?0:128)))>>>0
// Names that no source can spell come with two underscores, and spelled ones that
// start with two get a third. Private names also carry the number of their class,
// and patterns that of their attributes.
const plain=s=>s.startsWith('__"')?s.slice(2,s.lastIndexOf('@')+1):s.startsWith('___')?s.slice(1):s.startsWith('__#')?s.slice(s.indexOf('@')+1):s.startsWith('__')?s.slice(2):s
// Lines of numbers and text, which are either printed or folded into `sum`.
let sum=0,row=''
const num=(...all)=>{for(const x of all){if(one)row+=x+' ';else sum=mix(sum,x)}}
const line=text=>{if(one){console.log(row+text);row='';return}const t=bytes(text);sum=mix(sum,t.length);for(const x of t)sum=mix(sum,x)}
const label=text=>{if(one)row+=text}
// Many small projects open faster together, but too many hold a lot of memory.
const step=binding?100:1
let open
for(const [i,f] of files.entries()){
 if(binding?i%step===0:i===0){
  open?.dispose?.()
  open=api.createSnapshot({openProjects:configs.slice(i,i+step)})
 }
 const project=open.getProject(configs[binding?i:0])
 // The binder marks the nodes, so it has to run before the file is read.
 const problems=binding?project.program.getBindDiagnostics(f):project.program.getSyntacticDiagnostics(f)
 const file=project.program.getSourceFile(f)
 if(!file){console.log('missing',f);continue}
 const src=readFileSync(f,'utf8').replace(/^\uFEFF/,'')
 const at=new Uint32Array(src.length+2)
 let b=0
 for(let i=0;i<src.length;i++){at[i]=b;const c=src.charCodeAt(i);b+=c<128?1:c<2048?2:c>=0xd800&&c<0xe000?2:3}
 at[src.length]=b;at[src.length+1]=b+1
 // Two errors that differ only in the words filled into the message count once.
 const errors=[...new Set(problems.map(d=>[d.code,at[d.pos],at[d.end]].join(' ')))].map(e=>e.split(' ').map(Number))
 const found=[]
 sum=2166136261
 const show=(n,d)=>{
  label(' '.repeat(d))
  num(n.kind,at[n.pos],at[n.end],flags(n))
  line(TEXT.has(n.kind)?textOf(n,src):'')
  if(binding&&named(n))found.push(n)
  const kids=[];n.forEachChild(c=>{kids.push(c)})
  for(const c of kids)show(c,d+1)
  if(!one)num(1)
 }
 show(file,0)
 const tree=sum
 sum=2166136261
 // The checker marks a symbol that it has merged or replaced, which is no longer the binder's.
 let merged=false
 if(found.length){
  const symbols=project.checker.getSymbolAtLocation(found.map(n=>n.name))
  const about=new Map()
  const place=h=>{const n=h?.resolve(project);return n?[n.kind,at[n.pos]]:[0,0]}
  symbols.forEach((s,i)=>{
   if(!s)return
   merged||=(s.flags&(1<<25))!==0
   if(!about.has(s.id)){
    const up=s.getParent()
    // `sts` does not know the name of the file, which names its own symbol.
    const outer=up?up.escapedName.startsWith('"')&&up.declarations[0]?.kind===K.SourceFile?'missing':plain(up.escapedName):''
    about.set(s.id,[[s.flags,...place(s.valueDeclaration),...s.declarations.flatMap(place)],plain(s.escapedName),outer])
   }
   const [numbers,name,outer]=about.get(s.id)
   label('symbol ');num(at[found[i].pos],...numbers);line(name)
   label('  in ');line(outer)
  })
 }
 if(one)for(const e of errors)console.log('error',...e)
 else{
  let e=0;for(const [c,s,t] of errors)e=(e+mix(mix(mix(2166136261,c),s),t))>>>0
  console.log(tree,merged?'-':sum,e,f)
 }
}
// Let Node drain stdout. A forced exit can discard buffered rows on a busy pipe.
api.close?.()
