// One cached, static canvas per mode. No animation loop on mobile.
const colors = [
  ['#494bff', '#9981ff', '#f3ceff', '#97dbff'],
  ['#006691', '#24bdce', '#aaffd6', '#81e1ff'],
  ['#b14049', '#ffa34a', '#fff7b0', '#ff87a4'],
  ['#9825b5', '#ff609a', '#fcaaff', '#9d97ff'],
]
const cache = new Map()
export function artwork(idx) {
  if (cache.has(idx)) return cache.get(idx)
  const canvas = document.createElement('canvas')
  canvas.width = 1160
  canvas.height = 800
  const ctx = canvas.getContext('2d'),
    pal = colors[idx]
  ctx.translate(610, 392)
  ctx.rotate(-0.4 + idx * 0.23)
  ctx.scale(1.28, 1)
  const tau = 2 * Math.PI
  for (let line = 0; line < 136; line++) {
    const f = line / 136,
      phi = f * tau
    ctx.beginPath()
    for (let j = 0; j <= 400; j++) {
      const t = (j * tau) / 400
      const p = phi + 3 * t + 0.5 * Math.sin(t * 2 + idx)
      const r = 242 + 52 * Math.sin(t * 2 + 0.2) + 32 * Math.sin(t * 3 + idx) + 79 * Math.cos(p)
      const x = r * Math.cos(t) + 36 * Math.sin(p - 2 * t)
      const y = r * Math.sin(t) + 68 * Math.sin(p - t) + 17 * Math.cos(t * 4)
      ctx.lineTo(x, y)
    }
    const g = ctx.createLinearGradient(-200, -215, 160, 280)
    g.addColorStop(0, pal[0])
    g.addColorStop(0.22, pal[1])
    g.addColorStop(0.55, pal[2])
    g.addColorStop(0.8, pal[3])
    g.addColorStop(1, pal[0])
    ctx.globalCompositeOperation = 'lighter'
    ctx.strokeStyle = g
    ctx.globalAlpha = 0.19 + 0.19 * Math.pow(Math.sin(phi), 4)
    ctx.lineWidth = 1.55
    ctx.stroke()
  }
  cache.set(idx, canvas.toDataURL('image/webp', 0.95))
  return cache.get(idx)
}
