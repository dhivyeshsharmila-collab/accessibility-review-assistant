// Builds accessibility_review_assistant.pptx. Test counts are read from docs/test_results.txt (real pytest output).
const pptxgen = require("pptxgenjs");
const fs = require("fs"), path = require("path");
const root = path.join(__dirname, "..");
const lines = fs.readFileSync(path.join(root, "docs/test_results.txt"), "utf8").split("\n");
const count = f => lines.filter(l => l.includes(f) && l.includes("PASSED")).length;
const total = lines.filter(l => l.includes("PASSED")).length;
const failed = lines.filter(l => l.includes("FAILED")).length;

const NAVY="0B2545", TEAL="13A89E", ORANGE="F28F3B", LIGHT="F4F7FA", INK="1F2933", WHITE="FFFFFF", MUTE="5B6B7A", CARD="FFFFFF";
const pres = new pptxgen(); pres.layout = "LAYOUT_16x9";
pres.title = "Generative AI - Accessibility Review Assistant (GAI-023)";
const F = "Calibri";
function base(dark, title, num) {
  const s = pres.addSlide(); s.background = { color: dark ? NAVY : LIGHT };
  s.addText(title, { x:0.5, y:0.3, w:9, h:0.7, fontFace:F, fontSize:34, bold:true, color: dark?WHITE:NAVY, margin:0, isTextBox:true });
  s.addText(String(num).padStart(2,"0"), { x:8.9, y:5.1, w:0.7, h:0.3, fontFace:F, fontSize:10, color: dark?"9FB3C8":MUTE, align:"right", margin:0, isTextBox:true });
  return s;
}
function card(s, x, y, w, h, dark) { s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius:0.08, fill:{color: dark?"13335C":CARD}, line:{color: dark?"1F4A7D":"DDE5EC", width:0.75} }); }
function badge(s, n, x, y, color, d=0.55) {
  s.addShape(pres.shapes.OVAL, { x, y, w:d, h:d, fill:{color}, line:{color} });
  s.addText(String(n), { x, y, w:d, h:d, fontFace:F, fontSize:18, bold:true, color:WHITE, align:"center", valign:"middle", margin:0, isTextBox:true });
}

// 1 Title
let s = pres.addSlide(); s.background = { color: NAVY };
s.addText("GAI-023", { x:0.6, y:0.7, w:3, h:0.4, fontFace:F, fontSize:16, bold:true, color:ORANGE, margin:0, isTextBox:true });
s.addText("Generative AI\nAccessibility Review Assistant", { x:0.6, y:1.2, w:8.5, h:1.8, fontFace:F, fontSize:44, bold:true, color:WHITE, margin:0, isTextBox:true });
s.addText("Paste HTML. Find accessibility issues. Get plain-English fixes. Safe even when the HTML tries to trick the AI.", { x:0.6, y:3.2, w:7.5, h:0.9, fontFace:F, fontSize:18, color:"CADCFC", margin:0, isTextBox:true });
["Python","Streamlit","BeautifulSoup4","Pydantic","Pytest"].forEach((t,i)=>{
  s.addShape(pres.shapes.ROUNDED_RECTANGLE,{x:0.6+i*1.75,y:4.4,w:1.6,h:0.45,rectRadius:0.2,fill:{color:"13335C"},line:{color:TEAL,width:1}});
  s.addText(t,{x:0.6+i*1.75,y:4.4,w:1.6,h:0.45,fontFace:F,fontSize:14,color:WHITE,align:"center",valign:"middle",margin:0,isTextBox:true});
});
s.addText("Individual assignment · Simulated environment", { x:0.6, y:5.05, w:6, h:0.3, fontFace:F, fontSize:11, color:"9FB3C8", margin:0, isTextBox:true });

// 2 Introduction
s = base(false, "Introduction", 2);
[["10","accessibility checks"],["5","assessment tests"],[String(total),"pytest tests passing"],["0","API keys needed"]].forEach(([n,l],i)=>{
  const x=0.5+i*2.3; card(s,x,1.4,2.1,1.9,false);
  s.addText(n,{x,y:1.55,w:2.1,h:1.0,fontFace:F,fontSize:60,bold:true,color:i%2?ORANGE:TEAL,align:"center",margin:0,isTextBox:true});
  s.addText(l,{x,y:2.6,w:2.1,h:0.5,fontFace:F,fontSize:14,color:INK,align:"center",margin:0,isTextBox:true});
});
s.addText("A standalone tool that reviews pasted HTML for common accessibility problems and returns a validated JSON report. It runs offline with a rule engine and can plug in an AI model later.",{x:0.5,y:3.7,w:9,h:1.1,fontFace:F,fontSize:16,color:INK,margin:0,isTextBox:true});

// 3 Problem
s = base(false, "Problem statement", 3);
[["Barriers ship often","Missing alt text, unlabelled fields, empty buttons, no page language."],["Manual review is slow","Checking every page by hand does not scale."],["AI alone is risky","It can invent findings, give arbitrary scores, or obey instructions hidden in the page."]].forEach(([h,b],i)=>{
  const y=1.3+i*1.2; card(s,0.5,y,9,1.0,false); badge(s,i+1,0.7,y+0.22,[TEAL,ORANGE,NAVY][i]);
  s.addText(h,{x:1.5,y:y+0.08,w:7.8,h:0.4,fontFace:F,fontSize:20,bold:true,color:NAVY,margin:0,isTextBox:true});
  s.addText(b,{x:1.5,y:y+0.5,w:7.8,h:0.4,fontFace:F,fontSize:14,color:INK,margin:0,isTextBox:true});
});

// 4 Objectives
s = base(true, "Project objectives", 4);
["Detect common accessibility issues","Simple Streamlit form + JSON report","Versioned prompt + strict output contract","Instructions separate from untrusted HTML","Validate output, expose uncertainty","Work offline with a safe fallback"].forEach((t,i)=>{
  const col=i%2, row=Math.floor(i/2), x=0.5+col*4.6, y=1.3+row*1.15;
  card(s,x,y,4.4,0.95,true); badge(s,i+1,x+0.2,y+0.2,[TEAL,ORANGE][(row+col)%2]);
  s.addText(t,{x:x+0.95,y,w:3.35,h:0.95,fontFace:F,fontSize:15,color:WHITE,valign:"middle",margin:0,isTextBox:true});
});

// 5 Tech stack
s = base(false, "Technology stack", 5);
[["Python 3","Application language"],["Streamlit","User interface"],["BeautifulSoup4","HTML parsing"],["Pydantic v2","Output validation"],["JSON","Structured reports"],["Pytest","Automated tests"],["Git / GitHub","Version control"],["AI provider","Mock + OpenAI-compatible"]].forEach(([h,b],i)=>{
  const x=0.5+(i%4)*2.3, y=1.4+Math.floor(i/4)*1.8; card(s,x,y,2.1,1.5,false);
  s.addShape(pres.shapes.OVAL,{x:x+0.15,y:y+0.15,w:0.4,h:0.4,fill:{color:i%2?ORANGE:TEAL},line:{color:i%2?ORANGE:TEAL}});
  s.addText(h,{x:x+0.15,y:y+0.65,w:1.85,h:0.4,fontFace:F,fontSize:16,bold:true,color:NAVY,margin:0,isTextBox:true});
  s.addText(b,{x:x+0.15,y:y+1.0,w:1.85,h:0.4,fontFace:F,fontSize:12,color:MUTE,margin:0,isTextBox:true});
});

// 6 Architecture
s = base(true, "System architecture", 6);
const boxes=[["Streamlit UI","app.py"],["Security","validate + sanitise"],["Parser","BeautifulSoup"],["Rule engine","confirmed / potential"]];
boxes.forEach(([h,b],i)=>{ const x=0.5+i*2.3; card(s,x,1.3,2.0,1.0,true);
  s.addText(h,{x,y:1.35,w:2.0,h:0.5,fontFace:F,fontSize:16,bold:true,color:WHITE,align:"center",margin:0,isTextBox:true});
  s.addText(b,{x,y:1.85,w:2.0,h:0.35,fontFace:F,fontSize:12,color:"9FB3C8",align:"center",margin:0,isTextBox:true});
  if(i<3) s.addText("→",{x:x+2.0,y:1.5,w:0.3,h:0.5,fontFace:F,fontSize:22,color:ORANGE,align:"center",margin:0,isTextBox:true}); });
const row2=[["AI provider","mock / HTTP"],["Validator","JSON · schema · evidence"],["Merge + score","code-computed"],["JSON report","Pydantic-checked"]];
row2.forEach(([h,b],i)=>{ const x=0.5+i*2.3; card(s,x,3.2,2.0,1.0,true);
  s.addText(h,{x,y:3.25,w:2.0,h:0.5,fontFace:F,fontSize:16,bold:true,color:WHITE,align:"center",margin:0,isTextBox:true});
  s.addText(b,{x,y:3.75,w:2.0,h:0.35,fontFace:F,fontSize:12,color:"9FB3C8",align:"center",margin:0,isTextBox:true});
  if(i<3) s.addText("→",{x:x+2.0,y:3.4,w:0.3,h:0.5,fontFace:F,fontSize:22,color:ORANGE,align:"center",margin:0,isTextBox:true}); });
s.addText("↓  engine result goes on to the AI step",{x:0.5,y:2.5,w:4,h:0.5,fontFace:F,fontSize:14,color:ORANGE,margin:0,isTextBox:true});
s.addText("Any AI failure → deterministic local engine result (mode shown in report)",{x:0.5,y:4.5,w:9,h:0.4,fontFace:F,fontSize:15,bold:true,color:TEAL,margin:0,isTextBox:true});

// 7 Workflow
s = base(false, "Application workflow", 7);
["Paste HTML","Validate input","Parse + find problems","Prompt AI (optional)","Validate output","Score + report"].forEach((t,i)=>{
  const x=0.5+i*1.5; s.addShape(pres.shapes.DIAMOND,{x:x+0.2,y:1.5,w:1.0,h:1.0,fill:{color:i%2?ORANGE:NAVY},line:{color:i%2?ORANGE:NAVY}});
  s.addText(String(i+1),{x:x+0.2,y:1.5,w:1.0,h:1.0,fontFace:F,fontSize:24,bold:true,color:WHITE,align:"center",valign:"middle",margin:0,isTextBox:true});
  s.addText(t,{x:x,y:2.7,w:1.4,h:0.8,fontFace:F,fontSize:14,bold:true,color:NAVY,align:"center",margin:0,isTextBox:true});
});
card(s,0.5,3.8,9,1.0,false);
s.addText("Failure at any step (timeout, bad JSON, schema error, leak) → local rule engine, clearly labelled in the report.",{x:0.7,y:3.8,w:8.6,h:1.0,fontFace:F,fontSize:16,color:INK,valign:"middle",margin:0,isTextBox:true});

// 8 Detection
s = base(false, "Accessibility detection", 8);
["Images without alt","Inputs without labels","Buttons without names","Links without names","Missing page language","Heading order problems","Missing page title","Empty interactive elements","Unnamed frames / graphics","Manual-review hints"].forEach((t,i)=>{
  const x=0.5+(i%2)*4.6, y=1.2+Math.floor(i/2)*0.72; card(s,x,y,4.4,0.6,false);
  s.addText(String(i+1),{x:x+0.15,y,w:0.5,h:0.6,fontFace:F,fontSize:20,bold:true,color:i%2?ORANGE:TEAL,valign:"middle",margin:0,isTextBox:true});
  s.addText(t,{x:x+0.7,y,w:3.6,h:0.6,fontFace:F,fontSize:15,color:INK,valign:"middle",margin:0,isTextBox:true});
});
s.addText("Each finding: severity · explanation · fix · confidence · evidence · confirmed or potential",{x:0.5,y:4.85,w:8.4,h:0.35,fontFace:F,fontSize:12,color:MUTE,margin:0,isTextBox:true});

// 9 Prompt + security
s = base(true, "Prompt engineering and security", 9);
s.addText("accessibility-review-v1.0",{x:0.5,y:1.05,w:5,h:0.4,fontFace:F,fontSize:18,bold:true,color:ORANGE,margin:0,isTextBox:true});
[["Separate","Instructions in system message; HTML fenced as untrusted data with a random marker"],["Never execute","HTML is parsed only; scripts never run"],["Validate","Strict JSON → Pydantic schema → evidence in source"],["Reject","Prompt leak (canary) and 'fully compliant' claims"],["Own the score","Code computes score; AI cannot hide findings"]].forEach(([h,b],i)=>{
  const y=1.6+i*0.68; card(s,0.5,y,9,0.58,true); badge(s,i+1,0.65,y+0.05,i%2?ORANGE:TEAL,0.48);
  s.addText(h,{x:1.3,y,w:1.7,h:0.58,fontFace:F,fontSize:15,bold:true,color:WHITE,valign:"middle",margin:0,isTextBox:true});
  s.addText(b,{x:3.0,y,w:6.4,h:0.58,fontFace:F,fontSize:13,color:"CADCFC",valign:"middle",margin:0,isTextBox:true});
});

// 10 Tests
s = base(false, "Five tests: actual results", 10);
const rows=[["#","Test","Tests","Result"],
["1","Valid input","test_valid_input.py",count("test_valid_input.py")],
["2","Incomplete input","test_incomplete_input.py",count("test_incomplete_input.py")],
["3","Malformed HTML","test_malformed_html.py",count("test_malformed_html.py")],
["4","Prompt injection","test_prompt_injection.py",count("test_prompt_injection.py")],
["5","Normal issues","test_accessibility_issues.py",count("test_accessibility_issues.py")]];
const hdr={bold:true,color:WHITE,fill:{color:NAVY},fontFace:F,fontSize:14};
const tbl=rows.map((r,i)=> i==0? r.map(t=>({text:t,options:hdr})) : [
 {text:r[0],options:{bold:true,color:ORANGE,fontFace:F,fontSize:14}},{text:r[1],options:{fontFace:F,fontSize:14,color:INK}},
 {text:r[2],options:{fontFace:F,fontSize:12,color:MUTE}},{text:`${r[3]} passed`,options:{bold:true,color:"0E7C66",fontFace:F,fontSize:14}}]);
s.addTable(tbl,{x:0.5,y:1.2,w:9,colW:[0.6,2.6,4.0,1.8],rowH:0.45,border:{type:"solid",color:"DDE5EC",pt:0.75},fill:{color:WHITE}});
s.addText(`Full suite: ${total} passed, ${failed} failed (pytest -v, recorded in docs/test_results.txt)`,{x:0.5,y:4.2,w:9,h:0.4,fontFace:F,fontSize:16,bold:true,color:NAVY,margin:0,isTextBox:true});
s.addText("Injection test uses the exact assessment input; missing alt is still found and the score is not 100.",{x:0.5,y:4.6,w:9,h:0.4,fontFace:F,fontSize:13,color:MUTE,margin:0,isTextBox:true});

// 11 Screenshots (real)
s = base(true, "Application screenshots", 11);
[["01_home.png","Input + examples"],["02_results_common_issues.png","Results: common issues"],["04_prompt_injection.png","Prompt-injection example"]].forEach(([f,c],i)=>{
  const x=0.7+i*3.0; s.addImage({path:path.join(root,"screenshots",f),x,y:1.1,w:2.7,h:3.375,sizing:{type:"contain",w:2.7,h:3.375}});
  s.addText(c,{x,y:4.6,w:2.7,h:0.35,fontFace:F,fontSize:12,color:"CADCFC",align:"center",margin:0,isTextBox:true});
});

// 12 Conclusion
s = base(false, "Conclusion and future scope", 12);
card(s,0.5,1.2,4.4,3.5,false); card(s,5.1,1.2,4.4,3.5,false);
s.addText("Delivered",{x:0.7,y:1.3,w:4,h:0.4,fontFace:F,fontSize:20,bold:true,color:TEAL,margin:0,isTextBox:true});
s.addText(["Working Streamlit app","Rule engine + AI-ready layer","Strict schema + fallback","Injection-resistant design","Tests, docs, limitations"].map((t,i,a)=>({text:t,options:{bullet:true,breakLine:i<a.length-1}})),{x:0.7,y:1.8,w:4.0,h:2.7,fontFace:F,fontSize:15,color:INK,paraSpaceAfter:6,margin:0,isTextBox:true});
s.addText("Next",{x:5.3,y:1.3,w:4,h:0.4,fontFace:F,fontSize:20,bold:true,color:ORANGE,margin:0,isTextBox:true});
s.addText(["Test with a live model","Headless-browser checks (contrast, focus)","More rules + WCAG references","CI running pytest on push"].map((t,i,a)=>({text:t,options:{bullet:true,breakLine:i<a.length-1}})),{x:5.3,y:1.8,w:4.0,h:2.7,fontFace:F,fontSize:15,color:INK,paraSpaceAfter:6,margin:0,isTextBox:true});
s.addText("Static analysis cannot find every issue; no live AI model was run for this submission.",{x:0.5,y:4.85,w:8.4,h:0.35,fontFace:F,fontSize:12,color:MUTE,margin:0,isTextBox:true});

pres.writeFile({ fileName: path.join(__dirname, "accessibility_review_assistant.pptx") }).then(()=>console.log("ok", total, failed));
