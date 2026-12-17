// Project a rotating longitude grid onto a tilted hemisphere.
export function drawGlobe(canvas) {
  const ctx = canvas.getContext('2d');
  ctx.scale(2, 2);
  ctx.translate(260, 165);
  ctx.rotate(-0.32);
  const radius = 146;
  for (let lat = -87; lat < 90; lat += 2.8) {
    const angle = lat * Math.PI / 180;
    const width = radius * Math.cos(angle);
    for (let lon = -90; lon <= 90; lon += 410 / width) {
      const t = lon * Math.PI / 180;
      const x = width * Math.sin(t);
      const y = radius * Math.sin(angle) * .94 + width * Math.cos(t) * .34;
      ctx.fillStyle = 'rgba(122,188,255,' + (.16 + .48 * Math.cos(t)) + ')';
      ctx.beginPath();
      ctx.arc(x, y, 1.04, 0, 2 * Math.PI);
      ctx.fill();
    }
  }
  for (const [x,y,cx,cy,tx,ty] of [[-192,-70,-84,-190,33,-44],[-101,-20,52,-204,188,-19],[-160,11,-6,-100,130,22]]) {
    ctx.strokeStyle = 'rgba(157,205,255,.69)';
    ctx.beginPath();
    ctx.moveTo(x,y);
    ctx.quadraticCurveTo(cx,cy,tx,ty);
    ctx.stroke();
    for (const [px,py] of [[x,y],[tx,ty]]) {
      for (const r of [9,3.6]) {
        ctx.fillStyle = r === 9 ? '#ff925233' : '#ffa568';
        ctx.beginPath();
        ctx.arc(px,py,r,0,2*Math.PI);
        ctx.fill();
      }
    }
  }
}
