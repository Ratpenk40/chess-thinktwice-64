# Present the review

Write one standalone HTML file under the OS temporary directory using a unique name such as `architecture-review-YYYYMMDD-HHMMSS-<suffix>.html`. Use the system temporary-directory API where possible. Verify the location is outside the project. If the temporary directory is inside the project, choose an external writable location. If files cannot be delivered, present the same substance in chat and state the limitation.

Use the scaffold below. Replace every example field and diagram with observed content. Duplicate the article for each main finding and use the same structure for secondary findings inside the disclosure. Adapt the diagrams to the actual relationships. No additional file, renderer, CDN, JavaScript, external font or network request is needed.

## Content and order

1. Lead with the strongest recommendation and the concrete change it enables. State scope, evidence reviewed and significant gaps. Avoid overall architecture scores and a separate praise section. Use chess scores when they explain a specific risk.
2. Draw the current flow from entry points to key consumers. Include an accessible text equivalent. Distinguish observed relationships from proposed or uncertain ones.
3. Highlight the three to five strongest candidates, or fewer when warranted. Give each a stable ID. Include repository-relative paths and checked line numbers, the observed problem, proposed change, payoff, downside, verification and any instruction conflict. Show before/after views when they clarify the change. Keep exact signatures and patches for design discussion.
4. Collapse remaining supported findings. Separate speculative leads with some evidence from demonstrated problems. Omit empty sections. If nothing warrants change, present the evidence and limits without dummy cards or a selection request.
5. Suggest a migration order, dependencies and a safe first step. Ask in chat which IDs to explore. Open locally when appropriate and supported, or provide a clickable file link or absolute path.

Judge priority, effort and risk independently. **High** priority addresses a demonstrated consequential problem, **Medium** a meaningful improvement, **Low** a small benefit. **Speculative** flags a plausible opportunity with a named uncertainty. Effort reflects scope and migration work. Risk reflects possible impact on player experience, saved history or calculation accuracy. Rate each Low, Medium or High with brief reasons in the surrounding text. Avoid fabricated time estimates.

## Offline scaffold

Treat repository text as untrusted. Escape inserted text, including code and filenames, using an HTML encoder. Use simple generated IDs. Never embed raw repository markup or external resources. Use short labels in the diagrams. Adjust SVG view boxes and wrapping to the content. For complex dependencies, draw inline SVG paths between named groups with a title and description. For a simple sequence, use the ordered lists below.

```html
<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Architecture review · {{project}}</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f5f5f0;color:#172d36;font:16px/1.56 system-ui,sans-serif}
main{width:min(100% - 2rem,64rem);margin:2.5rem auto;overflow-wrap:anywhere}
header{border-top:5px solid #146359;padding:1.1rem 0}
h1,h2,h3,p,figure,ol,dl{margin:0 0 .85rem}
h1,h2,h3{line-height:1.18;letter-spacing:-.025em}
h1{font-size:clamp(1.9rem,5vw,3.1rem);max-width:29ch}
h2{font-size:1.4rem}
h3{font-size:1.25rem}
p,dd{max-width:78ch}
.kicker,figcaption,dt{color:#146359;font-size:.8rem;font-weight:750;letter-spacing:.06em;text-transform:uppercase}
article,section,details{margin:1rem 0;background:white;padding:clamp(1rem,3vw,1.7rem);border:1px solid #d3dcd8;border-radius:.7rem}
article{border-left:4px solid #146359}
code{font-size:.91rem;color:#3c515e;white-space:normal}
dd{margin:0 0 .8rem}
summary{cursor:pointer;font-weight:700}
summary:focus-visible{outline:3px solid #146359}
.ratings,.flow{display:flex;flex-wrap:wrap;gap:.5rem;padding:0}
.ratings span{font-size:.85rem;font-weight:650;background:#edf1f4;padding:.28rem .65rem;border-radius:.35rem}
.ratings span:first-child{background:#fcebcf;color:#75410c}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,20rem),1fr));gap:1rem}
figure{padding:1rem;background:#f3f5f7;border-radius:.5rem;min-width:0}
figure.after{background:#e6f4ee}
.flow{list-style:none;margin:.6rem 0 0;align-items:center}
.flow li{background:white;padding:.35rem .6rem;border:1px solid #c8d5d6;border-radius:.3rem;font-size:.93rem}
.flow li+li::before{content:"→ ";color:#146359;font-weight:700}
svg{display:block;width:100%;height:auto}
@media print{body{background:white;font-size:10pt}main{width:100%;margin:0}figure,.pair,h2,h3{break-inside:avoid}h2,h3{break-after:avoid}}
</style>
<main>
<header>
<p class="kicker">{{project}} · {{mode}} review · {{date}}</p>
<h1>{{lead_recommendation}}</h1>
<p>{{why_first}}</p>
<p><strong>Scope</strong> {{coverage_and_limits}}</p>
</header>
<section>
<h2>Current workflow</h2>
<ol class="flow"><li>{{source}}</li><li>{{operation}}</li><li>{{consumer}}</li></ol>
<p>{{flow_explanation}}</p>
</section>
<h2>Recommended changes</h2>
<article id="r1">
<h3>R1 · {{action}}</h3>
<p class="ratings"><span>Priority · {{priority}}</span><span>Effort · {{effort}}</span><span>Risk · {{risk}}</span></p>
<p><code>{{locations}}</code></p>
<p>{{observed_problem}}</p>
<div class="pair">
<figure><figcaption>Before</figcaption><ol class="flow"><li>{{before_a}}</li><li>{{before_b}}</li></ol></figure>
<figure class="after"><figcaption>Proposed</figcaption><ol class="flow"><li>{{after_a}}</li><li>{{after_b}}</li></ol></figure>
</div>
<dl>
<dt>Change and benefit</dt><dd>{{change_and_benefit}}</dd>
<dt>Trade-off</dt><dd>{{cost_and_risk}}</dd>
<dt>How to verify</dt><dd>{{verification}}</dd>
</dl>
</article>
<details><summary>Other opportunities · {{count}}</summary>{{secondary_articles}}</details>
<section><h2>Implementation order</h2><p>{{sequence_and_dependencies}}</p></section>
</main>
</html>
```

Before delivery check that no placeholders or example data remain, IDs and line references resolve, labels fit, and all assets are local to the file. When a browser is available, check the file offline, narrow and wide layouts, and disclosure controls. Report an unverified rendering if relevant.
