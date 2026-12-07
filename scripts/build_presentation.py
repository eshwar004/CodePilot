"""Build the honest demo deck; replace labeled screenshot slots with genuine captures."""
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt
from pathlib import Path

OUT = Path('deliverables/CodePilot_Phases_4_to_12_Presentation.pptx')
prs=Presentation(); prs.slide_width= Inches(13.333); prs.slide_height= Inches(7.5)
NAVY=RGBColor(25,43,68); BLUE=RGBColor(49,100,192); TEAL=RGBColor(13,148,136); LIGHT=RGBColor(241,245,249); SLATE=RGBColor(71,85,105); MUTED=RGBColor(100,116,139); WHITE=RGBColor(255,255,255); AMBER=RGBColor(180,83,9); RED=RGBColor(185,28,28)

def textbox(slide,x,y,w,h,text,size=18,color=NAVY,bold=False,fill=None,align=None):
    shape=slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)) if fill is None else slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is not None:
        shape.fill.solid(); shape.fill.fore_color.rgb=fill; shape.line.color.rgb=fill
    tf=shape.text_frame; tf.clear(); tf.word_wrap=True; tf.margin_left=Inches(.16); tf.margin_right=Inches(.16); tf.margin_top=Inches(.08); tf.margin_bottom=Inches(.06)
    p=tf.paragraphs[0]; p.text=text; p.font.name='Aptos'; p.font.size=Pt(size); p.font.bold=bold; p.font.color.rgb=color
    if align is not None: p.alignment=align
    return shape

def base(title, subtitle=None):
    s=prs.slides.add_slide(prs.slide_layouts[6]); s.background.fill.solid(); s.background.fill.fore_color.rgb=WHITE
    textbox(s,.55,.28,12.2,.55,title,27,NAVY,True)
    rule=s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(.55), Inches(.93), Inches(12.2), Inches(.035)); rule.fill.solid(); rule.fill.fore_color.rgb=BLUE; rule.line.color.rgb=BLUE
    if subtitle: textbox(s,.58,1.04,12.1,.44,subtitle,12,MUTED)
    textbox(s,.58,7.08,12,.22,'CodePilot AI · implementation checkpoint · 7 Dec 2026',9,MUTED)
    return s

s=prs.slides.add_slide(prs.slide_layouts[6]); s.background.fill.solid(); s.background.fill.fore_color.rgb=NAVY
textbox(s,.8,1.05,11.8,1.2,'CodePilot AI',40,WHITE,True)
textbox(s,.82,2.18,11.4,1.0,'Adaptive conversational context management',25,RGBColor(191,219,254),True)
textbox(s,.85,3.45,10.8,.8,'Implementation update · Phases 4–12 checkpoint',18,WHITE)
textbox(s,.85,5.7,11,.7,'Built on persistent repository conversations, semantic memory, and evidence-grounded RAG.',15,RGBColor(203,213,225))
textbox(s,.85,6.6,10,.3,'7 December 2026  |  Demo and research status',11,RGBColor(148,163,184))

s=base('What was implemented in this increment','The distinction between shipped code and validated research matters.')
for i,(h,b,c) in enumerate([
('Phase 4 · Summaries','Incremental, immutable versions. Facts keep source turn + checked quote.',TEAL),
('Phase 5 · Deduplication','Exact role/content duplicate removal. Evidence reuse is still outstanding.',AMBER),
('Phase 6 · Budgeting','Complete CodePilot allocates space to conversation and repository evidence.',BLUE),
('Phases 7–9 · Integration','Summary, memory, rewrite, allocator and inspectors are connected; more validation remains.',BLUE),
('Phase 10 · Runner','Scenario runner exports actual responses as JSON and metric rows as CSV.',TEAL),
('Phases 11–12 · Research','Ablations/statistics and final hardening are not complete.',RED)]):
    x=.65+(i%2)*6.15; y=1.75+(i//2)*1.55
    textbox(s,x,y,5.8,1.18,h+'\n'+b,16,NAVY,True,LIGHT)

s=base('Conversational pipeline','Conversation context can resolve references; repository claims still require repository evidence.')
steps=[('User turn','Question + prior branch history'),('Context stages','Rewrite · semantic memory · versioned summary'),('Budget & dedup','Prioritize recent context; reserve prompt space for code'),('Repository RAG','Retrieve, rank, select code chunks'),('Grounded answer','Citations from indexed source chunks')]
for i,(h,b) in enumerate(steps):
    x=.45+i*2.57
    textbox(s,x,2.6,2.18,1.5,h+'\n'+b,15,NAVY,True,LIGHT,PP_ALIGN.CENTER)
    if i<4:
        sh=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x+2.2), Inches(3.35), Inches(x+2.5), Inches(3.35)); sh.line.color.rgb=BLUE; sh.line.width=Pt(2)
textbox(s,.7,5.1,11.9,.72,'Guardrail: conversational memory and summaries are explicitly not source-code evidence.',17,TEAL,True)

s=base('Summary and context controls','Inspectors expose provenance and prompt-budget effects per turn.')
textbox(s,.65,1.75,5.8,1.5,'Versioned summary\n• Branch-specific versions\n• Source turn numbers and validated quotes\n• Original messages remain stored\n• Summary API usage is recorded',16,NAVY,True,LIGHT)
textbox(s,6.8,1.75,5.8,1.5,'Dynamic context allocation\n• Exact duplicate transcript messages removed\n• Recent turns kept as whole pairs\n• Follow-up context prioritized\n• Remaining repository budget recorded',16,NAVY,True,LIGHT)
textbox(s,.65,3.7,11.95,.6,'Insert genuine Ask CodePilot screenshot here: expanded “Conversation summary” + “Context allocation and deduplication”.',17,AMBER,True,RGBColor(255,251,235))
textbox(s,.65,4.65,11.95,.55,'Capture only after a real follow-up causes a summary update; do not use illustrative output.',13,MUTED)

s=base('Verification performed','Automated checks pass; real provider-backed multi-turn behavior still needs a demo run.')
for i,(a,b) in enumerate([
('90 passed','Backend unit tests · one existing dependency deprecation warning'),
('Production build passed','TypeScript compile and Vite build'),
('Migration 0011 applied','Docker Compose API started; Alembic advanced to summary table'),
('Health check passed','GET /health returned status ok'),
('No live LLM run','No summary-quality or measured savings claim is made here')]):
    textbox(s,.8,1.65+i*.9,2.5,.58,a,17,TEAL if i<4 else AMBER,True)
    textbox(s,3.5,1.65+i*.9,8.8,.58,b,15,SLATE)

s=base('Multi-turn experiment procedure','Use fixed repository commit and compare all strategies with the same ordered questions.')
textbox(s,.7,1.65,5.8,2.2,'1. Edit the scenario JSON with a completed repository UUID.\n2. Run scripts/run_conversation_experiment.py.\n3. Preserve results.json and metrics.csv unchanged.\n4. Repeat the run for several trials.',16,NAVY,True,LIGHT)
textbox(s,6.8,1.65,5.8,2.2,'The runner captures status, commit, stage latencies, token counts, costs and chunk counts. Human correctness/grounding remain unscored unless independently labeled.',16,NAVY,True,LIGHT)
textbox(s,.7,4.25,11.9,.78,'Insert measured chart from repeated CSV exports here. Include run count, error bars/dispersion, commit SHA and pricing ID.',17,AMBER,True,RGBColor(255,251,235))

s=base('Screenshot and chart checklist','Capture from the populated localhost:5173 origin so the repository selection is present.')
for i,t in enumerate(['Conversation history with multi-turn follow-up','Summary facts with source turn and quote','Context allocation before/after tokens and remaining code budget','Repository citations with path, line range and quote','Three-strategy comparison with actual tokens, latency and cost','Charts only after repeated actual runs; preserve N/A and failures']):
    textbox(s,.85,1.45+i*.73,11.6,.5,'□  '+t,16,NAVY,False,LIGHT)

s=base('Research limits and next work','Do not claim all Phases 4–12 are complete.')
textbox(s,.7,1.55,5.85,2.3,'Still required\n• Commit-safe repository evidence reuse\n• Repeated, labeled multi-turn dataset\n• Controlled ablations and statistical analysis\n• Full usage-cost reconciliation\n• Failure-path and end-to-end tests',16,NAVY,True,LIGHT)
textbox(s,6.8,1.55,5.85,2.3,'Claims supported now\n• Persistent branch-specific chats\n• Follow-up query rewriting and semantic memory\n• Versioned source-attributed summaries\n• Exact transcript dedup and budget inspector\n• Repeatable API scenario export',16,NAVY,True,LIGHT)
textbox(s,.75,4.55,11.7,.65,'The objective is reproducible evidence, including neutral or unfavorable results—not a guaranteed winner.',17,BLUE,True)

prs.save(OUT); print(OUT)
