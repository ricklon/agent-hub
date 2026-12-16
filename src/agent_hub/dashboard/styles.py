"""Dashboard layout and shared workspace visual theme."""

_CSS = """\
.cr-main{max-width:1600px;margin:0 auto;padding:24px max(4vw,16px) 56px}
.cr-main h2{font-size:24px}.cr-main h3{font-size:18px}
.cr-top .operator{margin-left:auto}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:1rem}
.operator{display:flex;align-items:center;gap:0.6rem;color:var(--cr-mute);font-size:0.85rem}
.operator-email{color:var(--cr-ink)}
.operator-role{font:700 11px/1.3 var(--cr-sans);text-transform:uppercase;letter-spacing:.02em;
  padding:3px 9px;border-radius:14px;border:2px solid var(--cr-key-edge);background:var(--cr-key);
  color:var(--cr-key-ink)}
.operator a{color:var(--cr-accent);text-decoration:none}
.operator a:hover{text-decoration:underline}
section{margin-bottom:2rem}
table{border-collapse:collapse;width:100%}
th,td{border:2px solid var(--cr-line);padding:0.5rem 0.75rem;text-align:left;vertical-align:top}
th{background:var(--cr-soft);white-space:nowrap}
tr:hover td{background:var(--cr-soft)}
.badge{font:700 11px/1.3 var(--cr-sans);text-transform:uppercase;letter-spacing:.02em;
  padding:2px 8px;border-radius:12px;border:2px solid var(--cr-key-edge);
  margin:0.1rem 0.1rem 0 0;display:inline-block;background:var(--cr-soft);color:var(--cr-ink)}
.badge-multi{background:var(--cr-go);color:var(--cr-go-ink)}
.badge-free{background:var(--cr-key);color:var(--cr-key-ink)}
.badge-paid{background:var(--cr-go);color:var(--cr-go-ink)}
.owner-filter{display:flex;gap:.4rem;align-items:center;flex-wrap:wrap;margin:.5rem 0;
  font-size:.85rem;color:var(--cr-mute)}
.owner-chip{background:var(--cr-soft);color:var(--cr-ink);border:2px solid var(--cr-line);border-radius:999px;
  padding:.15rem .7rem;font-size:.8rem;cursor:pointer}
.owner-chip:hover{background:var(--cr-line)}
.owner-chip[aria-pressed="true"]{background:var(--cr-blue);border-color:var(--cr-blue);color:#fff}
.owner-group th{text-align:left;background:var(--cr-panel);color:var(--cr-accent);padding-top:.7rem}
.owner-chip.selected{background:var(--cr-blue);border-color:var(--cr-blue);color:#fff}
.tool-console{border:var(--cr-edge);border-radius:var(--cr-radius);padding:.6rem;margin:.4rem 0;
  background:var(--cr-deep)}
.tool-console summary{cursor:pointer;color:var(--cr-accent)}
.tool-console input[type=text]{width:100%;box-sizing:border-box;margin:.35rem 0}
.tool-result{white-space:pre-wrap;background:var(--cr-console-bg);color:var(--cr-console-ink);font-family:var(--cr-mono);border:0;border-radius:var(--cr-radius-sm);
  padding:.4rem;margin-top:.35rem;font-size:.85rem;max-height:14rem;overflow:auto}
.badge-tool{background:var(--cr-blue);color:var(--cr-blue-ink)}
.badge-skill{background:var(--cr-blue);color:var(--cr-blue-ink)}
.badge-kind{background:var(--cr-blue);color:var(--cr-blue-ink)}
.status-active{color:var(--cr-ok)}
.status-idle{color:var(--cr-accent)}
.status-degraded{color:var(--cr-accent)}
.status-offline{color:var(--cr-mute)}
.status-discovered{color:var(--cr-accent)}
.lat{font-size:0.75rem;color:var(--cr-mute)}
.lat span{color:var(--cr-ink)}
.model{font-size:0.75rem;color:var(--cr-mute);display:block;margin-top:0.15rem}
input,select{background:var(--cr-panel);color:var(--cr-ink);border:2px solid var(--cr-line);
  padding:0.4rem 0.6rem;border-radius:var(--cr-radius-sm);margin-right:0.5rem}
button,.action-link{display:inline-flex;align-items:center;justify-content:center;gap:8px;
  padding:0 16px;border:3px solid var(--cr-key-edge);box-shadow:inset 0 0 0 2px var(--cr-key-rim);
  background:var(--cr-blue);color:var(--cr-blue-ink);font:700 13px/1 var(--cr-sans);
  text-transform:uppercase;letter-spacing:.02em;text-decoration:none;cursor:pointer}
button:hover,button:active,.action-link:active{transform:translateY(2px)}
button.primary,button:disabled{cursor:wait;opacity:0.65}
button.selected{background:var(--cr-go);color:var(--cr-go-ink)}
.msg{color:var(--cr-ok);margin-top:0.5rem}
.controls{display:flex;align-items:center;flex-wrap:wrap;gap:0.5rem;margin-bottom:1rem}
:where(a,button,input,select,textarea):focus-visible{outline:3px solid var(--cr-accent);
  outline-offset:2px}
.htmx-indicator{opacity:0}
#global-progress{position:fixed;z-index:100;top:0;left:0;right:0;padding:0.35rem 1rem;
  text-align:center;background:var(--cr-blue);color:var(--cr-blue-ink);font-weight:700;pointer-events:none;
  opacity:0;transition:opacity 120ms linear}
/* Show-delay: the dashboard polls a few regions every 1-5s, and each poll
   toggles this global indicator. A 600ms delay before it fades in means those
   quick requests finish first and never flash the banner, while a real
   navigation or a slow action still surfaces it. */
.htmx-request#global-progress{opacity:1;transition-delay:600ms}
@media (prefers-reduced-motion:reduce){#global-progress{transition:none}}
#global-feedback{position:fixed;z-index:101;right:1rem;bottom:1rem;max-width:28rem;
  border:3px solid var(--cr-red);border-radius:var(--cr-radius-sm);padding:0.75rem 1rem;background:var(--cr-panel);
  color:var(--cr-ink);font-weight:700;box-shadow:0 4px 20px var(--cr-shadow)}
#global-feedback:empty{display:none}
form.htmx-request{opacity:0.78}
"""

_CSS_EXTRA = """\
textarea{background:var(--cr-panel);color:var(--cr-ink);border:1px solid var(--cr-line);padding:0.4rem 0.6rem;
  border-radius:4px;width:100%;box-sizing:border-box;font-family:monospace;resize:vertical}
label{display:block;color:var(--cr-mute);font-size:0.8rem;margin-top:0.75rem;
  margin-bottom:0.2rem}
.field-row{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
.form-section{background:var(--cr-panel);border:var(--cr-edge);border-radius:var(--cr-radius);
  padding:1.25rem;margin-bottom:1.5rem}
.form-section h3{margin:0 0 1rem;color:var(--cr-accent)}
input[type=number]{width:6rem}
.doc-page{max-width:980px;line-height:1.55}
.doc-page h2{color:var(--cr-accent);margin-bottom:0.35rem}
.doc-page h3{color:var(--cr-ink);margin:1.25rem 0 0.4rem}
.doc-page p{color:var(--cr-ink)}
.doc-page ul{padding-left:1.4rem}
.doc-page li{margin:0.35rem 0}
.doc-muted{color:var(--cr-mute)}
.doc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:1rem}
.doc-card{background:var(--cr-panel);border:var(--cr-edge);border-radius:var(--cr-radius);padding:1rem}
.doc-card h3{margin-top:0;color:var(--cr-accent)}
.doc-flow{background:var(--cr-console-bg);color:var(--cr-console-ink);font-family:var(--cr-mono);border:0;border-radius:var(--cr-radius-sm);
  padding:1rem;white-space:pre-wrap;overflow:auto}
.spend-ok{color:var(--cr-ok)}
.spend-warn{color:var(--cr-accent)}
.spend-over{color:var(--cr-ink);font-weight:700}
.audit-success{color:var(--cr-ok)}
.audit-failure{color:var(--cr-ink);font-weight:700}
.section-heading{display:flex;justify-content:space-between;align-items:center;gap:1rem}
.section-heading h2,.section-heading p{margin:0 0 0.35rem}
.action-link{white-space:nowrap;min-height:40px}
.overview-grid{display:grid;grid-template-columns:repeat(4,minmax(120px,1fr));gap:0.75rem;
  margin-top:0.75rem}
.overview-card{background:var(--cr-panel);border:var(--cr-edge);border-radius:var(--cr-radius);padding:1rem}
.overview-value{font-size:1.8rem;display:block;color:var(--cr-ink)}
.overview-label{font-size:0.75rem;color:var(--cr-mute)}
.overview-good .overview-value{color:var(--cr-ok)}
.overview-warn .overview-value{color:var(--cr-accent)}
.overview-muted .overview-value{color:var(--cr-mute)}
.health-strip{margin:.25rem 0 .75rem;font-size:.85rem;color:var(--cr-mute)}
.health-strip .overview-good{color:var(--cr-ok)}.health-strip .overview-warn{color:var(--cr-accent)}
.health-strip a{color:var(--cr-accent);margin-left:.4rem}
.attention-panel{border:1px solid var(--cr-deep);background:var(--cr-deep);border-radius:6px;padding:1rem}
.attention-count{font-size:0.75rem;background:var(--cr-deep);color:var(--cr-accent);border-radius:999px;
  padding:0.15rem 0.45rem;vertical-align:middle}
.attention-list{display:grid;gap:0.6rem;margin-top:0.75rem}
.attention-item{display:flex;justify-content:space-between;align-items:center;gap:1rem;
  background:var(--cr-deep);border:2px solid var(--cr-line);border-radius:var(--cr-radius-sm);padding:0.75rem}
.attention-status{font-size:0.72rem;margin-left:0.5rem}
.attention-detail{font-size:0.75rem;color:var(--cr-mute);margin-top:0.25rem}
.attention-clear{display:flex;gap:0.75rem;align-items:center;border:1px solid var(--cr-deep);
  background:var(--cr-deep);border-radius:6px;padding:0.8rem 1rem;color:var(--cr-ok)}
.attention-clear span{color:var(--cr-mute);font-size:0.8rem}
.empty-state{text-align:center;max-width:650px;margin:4rem auto;padding:2rem;
  border:1px dashed var(--cr-line);border-radius:8px;background:var(--cr-panel)}
.empty-state h2{color:var(--cr-accent)}.empty-state p{line-height:1.6;color:var(--cr-mute)}
.empty-icon{font-size:2.5rem;color:var(--cr-accent)}.empty-actions{display:flex;gap:0.75rem;
  justify-content:center;margin-top:1.25rem}
@media (max-width:760px){
  .cr-main{padding:16px}
  header{align-items:flex-start;flex-direction:column}
  .operator{align-items:flex-start;flex-wrap:wrap}
  .overview-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .field-row{grid-template-columns:1fr}
  .attention-item,.section-heading{align-items:flex-start;flex-direction:column}
  .empty-actions{align-items:stretch;flex-direction:column}
  table{display:block;max-width:100%;overflow-x:auto}
  input:not([type=checkbox]),select,textarea{box-sizing:border-box;max-width:100%;width:100%}
  form[style*="display:flex"],form[style*="display:inline-flex"]{align-items:stretch!important;
    flex-direction:column}
  button,.action-link{min-height:44px}
}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
"""

WORKSPACE_CSS = """
button,input,select,textarea{font:inherit}
button,.action-link{border-radius:var(--cr-radius-sm);min-height:40px;box-sizing:border-box}
.action-link{display:inline-flex;align-items:center;justify-content:center}
input,select,textarea{background:var(--cr-panel);color:var(--cr-ink);border:2px solid var(--cr-line);
  padding:.55rem .7rem;border-radius:var(--cr-radius-sm)}
:where(a,button,input,select,textarea):focus-visible{outline:3px solid var(--cr-accent);outline-offset:3px}
.agent-card,.form-section,.doc-card,.overview-card,.workspace-panel{
  background:var(--cr-panel);border:var(--cr-edge);border-radius:var(--cr-radius);box-shadow:0 10px 30px var(--cr-shadow)}
.agent-card{display:flex;flex-direction:column;padding:1.25rem}
.agent-card:hover{border-top-color:var(--cr-blue);border-right-color:var(--cr-blue);border-bottom-color:var(--cr-blue)}
.agent-card-title a{color:var(--cr-ink);font-size:1.1rem}
.agent-card-actions{margin-top:auto;padding-top:1rem}
.agent-capabilities{padding-bottom:1rem}.agent-kind-icon{border-radius:.75rem;background:var(--cr-deep)}
.badge-kind{background:var(--cr-blue);color:var(--cr-blue-ink)}.status-healthy{color:var(--cr-ok)}
.workspace-intro{display:flex;justify-content:space-between;align-items:center;gap:1rem;
  flex-wrap:wrap;margin:1rem 0 2rem}
.workspace-intro h2{font-size:1.8rem;margin:0}.workspace-intro p{color:var(--cr-mute);margin:.4rem 0}
.workspace-panel{padding:1.25rem;margin:1rem 0}
.workspace-panel h2{margin-top:0;color:var(--cr-accent)}.workspace-panel summary{cursor:pointer}
#voicestate{min-width:0;flex-wrap:wrap}#voicehint{flex-basis:100%}
@media(max-width:760px){.cr-main{padding:16px}.workspace-intro{align-items:stretch;
  flex-direction:column}.workspace-panel{padding:1rem}}
@media(prefers-reduced-motion:reduce){.voice-live #voicedot{animation:none}}
"""

DASHBOARD_CSS = _CSS + _CSS_EXTRA + WORKSPACE_CSS
