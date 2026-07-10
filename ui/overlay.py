"""The interactive pin overlay: HTML builder plus the CSS/JS injected once.

The overlay is the live result view. Pins are absolutely-positioned elements over
a (downscaled) image; the user drags them to reposition and clicks the x to
delete. Coordinates are 0-1 fractions, so they map cleanly from the downscaled
display image to the full-res export.

Persistence is two-pronged and avoids the fragile "set a hidden field from JS"
pattern:
  - Per-image edits live in window.__coraAll keyed by image index, so switching
    images always restores that image's edited pins (no server round trip).
  - When the server needs the live pins (table refresh, download), the event's
    js function RETURNS window.__coraPins into an input slot, which Gradio passes
    to the Python handler. JS never has to push a value into a Gradio component.
"""
from __future__ import annotations

import html
import json


def overlay_html(data_uri: str, pins: list[dict], idx: int = 0) -> str:
    """Build the overlay markup for image `idx`. JS wires it up via coraInit().

    Pin data and the image index ride in data- attributes (attributes survive
    HTML sanitization; a <script> tag might not).
    """
    if not data_uri:
        return ""
    pins_attr = html.escape(json.dumps(pins or []), quote=True)
    return (
        '<div class="cora-wrap">'
        f'<div class="cora-stage" data-idx="{int(idx)}" data-pins="{pins_attr}">'
        f'<img class="cora-img" src="{data_uri}" draggable="false" alt="uploaded image"/>'
        '<div class="cora-pin-layer"></div>'
        '</div>'
        '<div class="cora-legend"></div>'
        '</div>'
        '<div class="cora-hint">Drag a pin to reposition it. Click the x on a pin '
        'to remove it. Then use Download to save the marked image.</div>'
    )


# Injected once into <head>. Defines the window.cora* helpers and the styles.
HEAD = r"""
<style>
  .cora-wrap { display:flex; gap:18px; flex-wrap:wrap; align-items:flex-start; }
  .cora-stage { position:relative; display:block; width:fit-content; max-width:680px;
                line-height:0; user-select:none; touch-action:none; }
  .cora-img { display:block; max-width:100%; height:auto; border-radius:6px; }
  .cora-pin-layer { position:absolute; inset:0; }
  .cora-pin { position:absolute; transform:translate(-50%,-50%);
              border-radius:50%; border:2px solid #1e1e1e; color:#141414;
              display:flex; align-items:center; justify-content:center;
              font-weight:700; cursor:grab; box-shadow:0 1px 4px rgba(0,0,0,.4);
              line-height:1; touch-action:none; }
  .cora-pin:active { cursor:grabbing; }
  .cora-x { position:absolute; top:-8px; right:-8px; width:18px; height:18px;
            border-radius:50%; background:#1e1e1e; color:#fff; font-size:13px;
            display:flex; align-items:center; justify-content:center; cursor:pointer;
            border:1px solid #fff; }
  .cora-legend { min-width:240px; max-width:420px; font-size:14px; line-height:1.35; }
  .cora-leg-row { display:flex; gap:8px; margin-bottom:8px; align-items:flex-start; }
  .cora-leg-sw { flex:0 0 auto; width:22px; height:22px; border-radius:4px;
                 border:1px solid #999; color:#141414; font-weight:700; font-size:13px;
                 display:flex; align-items:center; justify-content:center; }
  .cora-leg-match { color:#1c5c96; }
  .cora-leg-empty { color:#888; }
  .cora-hint { margin-top:10px; font-size:12px; color:#888; }
</style>
<script>
  if(!window.__coraAll) window.__coraAll = {};
  function coraColor(c){ return c==='high' ? '#4ade80' : (c==='low' ? '#f87171' : '#facc15'); }
  function coraEsc(s){ return String(s).replace(/[&<>"]/g, function(c){
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function coraSplit(label){
    var parts = String(label).split(/\s+[—–-]\s+/);
    return [parts[0]||'', parts.slice(1).join(' - ')||''];
  }
  // Ask the server to rebuild the table from the current pins (used after a delete
  // and after switching images). The refresh button's js reads window.__coraPins.
  function coraTriggerRefresh(){
    var b = document.querySelector('#cora-refresh button');
    if(b) b.click();
  }
  function coraRenderLegend(){
    var leg = document.querySelector('.cora-legend');
    if(!leg) return;
    var pins = window.__coraPins || [];
    if(!pins.length){ leg.innerHTML = '<div class="cora-leg-empty">No pins.</div>'; return; }
    var html = '';
    pins.forEach(function(p,i){
      var parts = coraSplit(p.label);
      html += '<div class="cora-leg-row">'
            + '<span class="cora-leg-sw" style="background:'+coraColor(p.confidence)+'">'+(i+1)+'</span>'
            + '<span><b>'+coraEsc(parts[0])+'</b> ('+coraEsc(p.confidence)+')'
            + (parts[1] ? '<br><span class="cora-leg-match">→ '+coraEsc(parts[1])+'</span>' : '')
            + '</span></div>';
    });
    leg.innerHTML = html;
  }
  function coraAttachDrag(pin, i){
    pin.addEventListener('pointerdown', function(ev){
      if(ev.target.classList.contains('cora-x')) return;
      ev.preventDefault();
      var stage = pin.closest('.cora-stage');
      var rect = stage.getBoundingClientRect();
      try { pin.setPointerCapture(ev.pointerId); } catch(e){}
      function move(e){
        var x = (e.clientX - rect.left) / rect.width;
        var y = (e.clientY - rect.top) / rect.height;
        x = Math.min(Math.max(x,0),1); y = Math.min(Math.max(y,0),1);
        pin.style.left = (x*100)+'%'; pin.style.top = (y*100)+'%';
        if(window.__coraPins[i]){ window.__coraPins[i].x = +x.toFixed(4);
                                  window.__coraPins[i].y = +y.toFixed(4); }
      }
      function up(){ pin.removeEventListener('pointermove', move);
                    pin.removeEventListener('pointerup', up); }
      pin.addEventListener('pointermove', move);
      pin.addEventListener('pointerup', up);
    });
  }
  function coraRenderPins(){
    var stage = document.querySelector('.cora-stage');
    if(!stage) return;
    var layer = stage.querySelector('.cora-pin-layer');
    layer.innerHTML = '';
    var r = Math.max(14, stage.clientWidth * 0.026);
    (window.__coraPins || []).forEach(function(p,i){
      var pin = document.createElement('div');
      pin.className = 'cora-pin';
      pin.style.left = (p.x*100)+'%'; pin.style.top = (p.y*100)+'%';
      pin.style.width = pin.style.height = (2*r)+'px';
      pin.style.background = coraColor(p.confidence);
      pin.style.fontSize = Math.round(r*0.95)+'px';
      pin.textContent = (i+1);
      var x = document.createElement('span');
      x.className = 'cora-x'; x.textContent = '×';
      x.addEventListener('click', function(ev){
        ev.stopPropagation();
        window.__coraPins.splice(i,1);   // mutates the array held in __coraAll[idx]
        coraRenderPins(); coraRenderLegend(); coraTriggerRefresh();
      });
      pin.appendChild(x);
      coraAttachDrag(pin, i);
      layer.appendChild(pin);
    });
  }
  window.coraInit = function(){
    var stage = document.querySelector('.cora-stage');
    if(!stage){ window.__coraPins = []; coraRenderLegend(); return; }
    var idx = parseInt(stage.getAttribute('data-idx') || '0', 10);
    if(!window.__coraAll) window.__coraAll = {};
    var pins;
    if(window.__coraAll[idx]){
      pins = window.__coraAll[idx];              // restore this image's edits
    } else {
      try { pins = JSON.parse(stage.getAttribute('data-pins') || '[]'); }
      catch(e){ pins = []; }
      window.__coraAll[idx] = pins;              // first view: seed from server
    }
    window.__coraPins = pins;                     // same reference: edits persist in __coraAll
    coraRenderPins();
    coraRenderLegend();
    coraTriggerRefresh();                         // keep the table in step with shown pins
  };
  window.coraReset = function(){ window.__coraAll = {}; window.__coraPins = []; };
  window.coraClear = function(){
    window.__coraAll = {}; window.__coraPins = [];
    coraRenderPins(); coraRenderLegend();
  };
</script>
"""
