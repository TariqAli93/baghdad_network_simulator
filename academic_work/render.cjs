const fs=require("node:fs");
(async()=>{const {PresentationFile,FileBlob}=await import(require("url").pathToFileURL(require.resolve("@oai/artifact-tool")).href);
const p=await PresentationFile.importPptx(await FileBlob.load(process.argv[2]));
for(let i=0;i<+process.argv[3];i++){const b=await p.export({slide:p.slides.items[i],format:'png',scale:+process.argv[4]});fs.writeFileSync('r'+i+'.png',Buffer.from(await b.arrayBuffer()))}
})().catch(e=>{console.error(e.message,e.stack?.slice(-400));process.exitCode=1})
