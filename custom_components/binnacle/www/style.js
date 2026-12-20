export const style = /* css */ `
:host{display:block;height:100%;font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;-webkit-font-smoothing:antialiased}
*{box-sizing:border-box}
[hidden]{display:none!important}
.shell{--bg:#f3f6f8;--surface:#fff;--fg:#172c3c;--dim:#566d7e;--line:#e0e7eb;--soft:#e9f6f4;--accent:#06746b;--grid:#cee3e5;--sea:#e5f1f2;--land:#398d83;--shade:0 3px 12px #17355312;--red:#b52f4a;container-type:inline-size;background:var(--bg);color:var(--fg);font-size:14px;line-height:1.45;min-height:100%}
.dark{--bg:#101b24;--surface:#1a2a37;--fg:#f1f6fa;--dim:#abc0cf;--line:#344958;--soft:#183d3e;--accent:#66dfca;--grid:#254452;--sea:#16333e;--land:#7ddacc;--red:#ff9bb0;--shade:0 2px 12px #0003;color-scheme:dark}
.panel{height:100%;overflow:auto;overscroll-behavior:contain}
.card{border:1px solid var(--line);border-radius:var(--ha-card-border-radius,18px);overflow:hidden;min-height:0}
button,select,input{cursor:pointer;font:inherit;color:inherit;accent-color:var(--accent)}
button,select{background:var(--surface);border:1px solid var(--line);border-radius:12px;display:inline-flex;align-items:center;justify-content:center;gap:7px;padding:10px 15px;min-height:42px;font-weight:600;transition:background .15s,color .15s}
button:hover{background:var(--soft)}
button:focus-visible,select:focus-visible,input:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.ic{fill:none;stroke:currentColor;stroke-width:1.9;stroke-linejoin:round;stroke-linecap:round;width:19px;height:19px;flex:none}
header,.brand,nav,.connection,.subhead,.info,.actions,.detail,.player,.metrics,.battery,.map-tag,.north,.map-tools,.roster,.triplist,.empty{display:flex;align-items:center}
header{justify-content:space-between;padding:16px 28px;gap:10px;background:var(--surface);border-bottom:1px solid var(--line)}
.brand{font-size:23px;letter-spacing:-.9px;gap:11px;flex:1}
.logo{width:38px;height:38px}
nav{gap:3px;padding:4px;border-radius:15px;background:var(--bg)}
nav button{color:var(--dim);font-size:14px;min-height:36px;background:none;border:none;padding:8px 20px}
nav [aria-pressed=true]{color:var(--accent);background:var(--surface);box-shadow:var(--shade)}
.connection{flex:1;justify-content:flex-end;color:var(--dim);gap:6px;font-size:13px;font-weight:500}
.connection .ic{width:16px}
main{max-width:1700px;margin:auto;display:grid;grid-template-columns:clamp(310px,28%,410px) minmax(0,1fr);gap:20px;padding:24px;min-height:620px}
.panel main{height:calc(100% - 78px)}
.card main{padding:14px;gap:14px}
aside,section{min-width:0;min-height:0;background:var(--surface);border:1px solid var(--line);box-shadow:0 3px 10px #122e4204;border-radius:22px;overflow:hidden}
aside{overflow:auto;padding:20px 16px}
h2,p{margin:0}
h2{font-size:21px;font-weight:660;letter-spacing:-.55px;line-height:1.25;overflow-wrap:anywhere}
.subhead{gap:10px;padding:4px 6px 20px}
.subhead span{font-size:13px;padding:2px 9px;border-radius:20px;background:var(--bg);font-weight:650;color:var(--dim)}
.roster,.triplist,.empty{align-items:stretch;flex-direction:column;gap:7px}
.member,.trip{padding:16px 12px;justify-content:flex-start;gap:13px;border:1px solid transparent;border-radius:16px;text-align:left;width:100%;min-width:0}
.member[aria-pressed=true],.trip[aria-pressed=true]{border-color:color-mix(in srgb,var(--accent) 32%,transparent);background:var(--soft)}
.avatar{width:47px;height:47px;flex:none;display:grid;place-items:center;border-radius:50%;background:var(--tone);color:white;font-size:17px;font-weight:650;letter-spacing:-.5px}
.names,.meta,.trip,.info>div{display:flex;flex-direction:column;min-width:0;font-weight:400}
.names{gap:3px;flex:1}
.names>*,.trip>*{text-overflow:ellipsis;overflow:hidden;white-space:nowrap;max-width:100%}
strong{font-weight:650;font-size:16px;letter-spacing:-.2px}
small,.meta,.trip span,.info span:not(.avatar),.credit,.scale,.empty span{color:var(--dim);font-weight:450;font-size:13px}
.meta{gap:16px;align-items:flex-end;align-self:center}
.meta .ic{width:15px}
.battery{gap:5px;font-size:12px;font-weight:600}
.battery i{position:relative;border:1.5px solid currentColor;border-radius:3px;width:18px;height:10px;padding:1px}
.battery i:after{content:"";position:absolute;right:-3px;width:1.5px;top:2px;height:4px;background:currentColor}
.battery b{display:block;background:var(--accent);height:100%;border-radius:1px}
.low{color:var(--red)} .low b{background:currentColor}
section{display:flex;flex-direction:column;overflow-y:auto}
.mapwrap{position:relative;flex:1;min-height:320px;isolation:isolate}
.chart,.tiles,.pins,.overlay{width:100%;height:100%;position:absolute;inset:0;overflow:hidden}
.chart{touch-action:none;user-select:none;cursor:grab}
.chart:active{cursor:grabbing}
.tiles{background-color:var(--sea);background-image:linear-gradient(to right,var(--grid) 1px,transparent 1px),linear-gradient(to bottom,var(--grid) 1px,transparent 1px),radial-gradient(var(--land) .75px,transparent 1px);background-size:64px 64px,64px 64px,64px 64px}
.tiles img{position:absolute;top:0;left:0}
.ring,.stem{fill:none;stroke:var(--land);stroke-opacity:.24;stroke-dasharray:3 6}
.zone{fill:var(--land);fill-opacity:.13;stroke:var(--land);stroke-dasharray:5 4;stroke-width:1.5}
.center{fill:var(--land);stroke:var(--surface);stroke-width:2}
.trail,.under{stroke:#087e78;stroke-width:5;stroke-linecap:round;stroke-linejoin:round;fill:none}
.under{stroke:white;stroke-width:9}
.end,.zone-label,.scale,.credit,.map-tag,.north,.map-tools,.pin,.cursor,.everyone{position:absolute}
.zone-label,.credit,.scale{background:color-mix(in srgb,var(--surface) 88%,transparent);padding:2px 7px;border-radius:6px;font-size:11px;font-weight:550}
.zone-label{transform:translateX(-50%);color:var(--accent);font-weight:650;white-space:nowrap;max-width:135px;overflow:hidden;text-overflow:ellipsis;font-size:13px}
.end,.cursor{width:27px;height:27px;background:#17384a;transform:translate(-50%,-50%);display:grid;place-items:center;border:2px solid white;color:white;border-radius:50%;font-weight:bold;box-shadow:var(--shade)}
.cursor{width:19px;height:19px;background:#ef813f;border:3px solid white;top:-10px;left:-10px;box-shadow:0 0 0 6px #ef813f44}
.pin{padding:0;border:0;background:none!important;transform:translate(-50%,-100%);flex-direction:column-reverse;gap:5px;min-height:0}
.pin span{display:grid;place-items:center;color:white;background:var(--tone);box-shadow:0 3px 7px #153a4f38;border:3px solid white;width:43px;height:43px;border-radius:50%;font-size:16px}
.pin b{border-radius:8px;background:var(--surface);font-size:12px;box-shadow:var(--shade);padding:4px 9px;max-width:76px;text-overflow:ellipsis;overflow:hidden;white-space:nowrap}
.pin.chosen{z-index:1}
.pin.chosen span{box-shadow:0 0 0 6px color-mix(in srgb,var(--tone) 20%,transparent),0 4px 8px #153a4f48}
.pin.old{filter:grayscale(1)}
.map-tag,.north,.map-tools,.everyone{background:var(--surface);box-shadow:var(--shade);border-radius:13px;z-index:2}
.map-tag,.everyone{top:17px;left:17px;gap:8px;padding:9px 13px;font-size:13px;font-weight:600}
.map-tag:before{content:"";width:8px;height:8px;background:var(--accent);border-radius:100%}
.north{top:17px;right:17px;flex-direction:column;width:36px;height:44px;justify-content:center;color:var(--accent);font-size:11px;font-weight:700}
.map-tools{bottom:38px;right:17px;flex-direction:column;overflow:hidden}
.map-tools button{width:41px;padding:0;border:0;border-radius:0}
.map-tools button+button{border-top:1px solid var(--line)}
.credit{right:8px;bottom:7px} .credit a{color:inherit}
.scale{bottom:10px;left:14px;border:1px solid currentColor;border-top:0;border-radius:1px;white-space:nowrap;text-align:center;padding:1px 0}
article{padding:23px 25px;border-top:1px solid var(--line)}
.detail{gap:18px;justify-content:space-between;flex-wrap:wrap}
.info{gap:13px;min-width:0;flex:1 1 230px;overflow-wrap:anywhere}
.info>div{gap:4px}
.info small{font-weight:600;color:var(--accent)}
.info h2{font-size:23px}
.actions{gap:9px;margin-top:21px;flex-wrap:wrap}
.actions small{margin-left:auto}
.primary,.primary:hover{background:#087e78;color:#fff;border-color:transparent}
.danger{color:var(--red);border-color:color-mix(in srgb,var(--red) 25%,transparent);background:color-mix(in srgb,var(--red) 5%,var(--surface))}
.metrics{gap:20px;flex-wrap:wrap}
.metrics div{display:grid;gap:3px}
.metrics div+div{padding-left:20px;border-left:1px solid var(--line)}
article> .metrics{margin:22px 0}
.label-stop,.trip-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.label-stop{flex:1}
article>.label-stop,.trip-actions:has(button){margin-top:16px}
.label-stop button{color:var(--accent);font-size:13px;padding:8px 12px}
.label-stop.frequent{background:var(--soft);padding:12px 14px;border-radius:14px}
.label-stop.frequent div{flex:1;min-width:132px;display:grid;gap:2px}
.label-stop.frequent strong{font-size:14px;color:var(--accent)}
.trip .visit-tag{font-size:12px;color:var(--accent);font-weight:600}
.trip-actions .remove-trip{border-color:transparent;color:var(--red);font-size:13px;margin-left:auto;padding:8px}
.remove-trip:hover{background:color-mix(in srgb,var(--red) 8%,var(--surface))}
.stop-dialog label{display:grid;gap:5px;font-weight:600;margin-bottom:14px}
.stop-dialog input{width:100%;padding:10px;border:1px solid var(--line);background:var(--bg);border-radius:10px;font-size:16px;cursor:text;font-weight:400}
.stop-dialog .stop-details{white-space:pre-line;overflow-wrap:anywhere;color:var(--fg);background:var(--bg);padding:12px;border-radius:12px}
.stop-dialog .actions{justify-content:flex-end}
.trip-heading,.exports{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.trip-heading{justify-content:space-between}
.exports button{color:var(--accent);font-size:13px;padding:9px 12px}
.exports .ic{width:17px;height:17px}
.player{border-top:1px solid var(--line);padding-top:15px;gap:14px;flex-wrap:wrap}
.player input{flex:auto;min-width:80px}
.player output{min-width:118px;font-size:13px;font-weight:550}
select{width:100%;margin-bottom:12px}
.trip{align-items:flex-start;gap:5px;padding:15px}
.trip strong{font-size:15px;padding-left:19px;position:relative}
.trip strong:before{content:"";width:6px;height:6px;position:absolute;top:6px;left:0;border-radius:50%;border:2px solid var(--accent)}
.trip strong+strong:before{background:var(--accent)}
.trip small{margin-bottom:5px}
.trip span{margin-top:5px}
dialog{width:min(90%,390px);border:none;border-radius:22px;background:var(--surface);color:var(--fg);padding:28px;box-shadow:var(--shade)}
dialog::backdrop{background:#102d4266}
dialog p{margin:14px 0;color:var(--dim)}
.toast{pointer-events:none;position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:#102d42;color:white;z-index:5;padding:13px 20px;box-shadow:var(--shade);border-radius:14px}
.message,.empty{padding:40px;text-align:center;color:var(--dim);align-items:center}
.empty{padding:20px}.empty b{color:var(--fg);font-size:17px}
@container (max-width:1060px){
  main{grid-template-columns:294px minmax(0,1fr);padding:14px;gap:14px}
  aside{padding:15px 10px}
  .member{gap:10px;padding:13px 10px}
  article{padding:18px}
  .metrics{gap:14px}.metrics div+div{padding-left:14px}
  .detail-side{flex-basis:100%}
}
@container (max-width:780px){
  header{padding:12px 14px}
  .brand{font-size:21px;gap:8px}.logo{width:32px;height:32px}
  .connection{display:none}
  nav button{padding:8px 13px}
  main,.panel main,.card main{display:flex;flex-direction:column;padding:12px;gap:12px;height:auto;min-height:0}
  section{order:-1}
  .mapwrap{min-height:clamp(255px,37dvh,380px)}
  .card .mapwrap{min-height:260px}
  .panel main{padding-bottom:calc(20px + env(safe-area-inset-bottom))}
  aside{padding:14px 10px}
  .subhead{padding:3px 8px 12px}
  .subhead h2,.info h2,h2{font-size:19px}
  .avatar{width:40px;height:40px;font-size:15px}
  .metrics{justify-content:space-between;gap:8px}
  .metrics div+div{padding-left:10px}
  .info .avatar{display:none}
  .detail{gap:13px}.actions{margin-top:14px}
  .actions button{padding:9px 12px;flex:auto}
  .actions small{margin-left:0}
  .trip-actions .label-stop.frequent{flex-basis:100%}
  .trip-actions{gap:4px}
  .exports{width:100%;gap:6px}
  .exports button{flex:1 1 auto;padding:9px 6px}
  .player{gap:9px}.player input{order:2;min-width:100%}
  .roster{gap:2px}
  .member{padding:12px}
  .map-tag,.everyone{top:12px;left:12px}.north{top:12px;right:12px}
  .map-tools{right:12px;bottom:33px}.map-tools button{min-height:38px;width:38px}
}
@container (max-width:450px){
  .brand{font-size:19px}.brand .logo{width:29px;height:29px}
  .panel .brand .logo{display:none}
  header{padding:9px 10px}nav button{font-size:13px;padding:7px 11px}
  nav .ic{display:none}article{padding:14px}
  .actions{gap:6px}.actions button{padding:9px 8px;gap:5px;font-size:13px}
  .metrics strong{font-size:14px}.metrics small{font-size:12px}
  main,.panel main,.card main{padding:8px;gap:8px}
  .panel main{padding-bottom:calc(20px + env(safe-area-inset-bottom))}
  .chart{touch-action:none}
  .member{padding:10px 8px}.meta{gap:10px}
}
@container (max-width:320px){
  .brand .logo, .actions .ic{display:none}
  .brand{font-size:16px}nav button{padding:6px 8px}
  header{flex-wrap:wrap}.metrics{display:grid;grid-template-columns:1fr 1fr}
  .metrics div+div{border:none;padding:0}
}
`;
