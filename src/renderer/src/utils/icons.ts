/** 图标只用本地路径，打包后和离线环境都不需要下载字体或加载图标服务。 */
const paths = {
  terminal: 'm5 6 6 6-6 6m9 0h5',
  calculator:
    'M6 2h12q2 0 2 2v16q0 2-2 2H6q-2 0-2-2V4q0-2 2-2ZM8 7h8M8 12h.1m3.9 0h.1m3.9 0h.1M8 17h.1m3.9 0h.1m3.9 0h.1',
  tools: 'M21 6a6 6 0 0 1-7.8 7.7l-7 7a2.2 2.2 0 0 1-3-3l7-7A6 6 0 0 1 18 3l-4 4 3 3Z',
  book: 'M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2Zm0 0v15',
  panel: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm10 0v16',
  compose:
    'M12 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-7M17.8 3.2a2.1 2.1 0 0 1 3 3L11 16l-4 1 1-4Z',
  search: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5',
  chat: 'M21 11.5a9 8.5 0 0 1-9 8.5q-2.4 0-4.2-.9L3 20.5l1.4-4.6A8.5 8.5 0 0 1 3 11.5a9 8.5 0 0 1 18 0Z',
  more: 'M5 12h.1m6.9 0h.1m6.9 0h.1',
  down: 'M12 4v16m-7-7 7 7 7-7',
  up: 'M12 20V4m-7 7 7-7 7 7',
  plus: 'M12 4v16M4 12h16',
  stop: 'M6 6h12v12H6Z',
  bot: 'M12 7V3H9m-3 4h12q3 0 3 3v7q0 3-3 3H6q-3 0-3-3v-7q0-3 3-3ZM9 12v3m6-3v3M1 12v3m22-3v3',
  keyboard:
    'M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 12h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M9 15h6',
  moon: 'M20.8 13A9 9 0 1 1 11 3.2 7.8 7.8 0 0 0 20.8 13Z',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5',
  eraser:
    'm10 20-7-7a2 2 0 0 1 0-3l7-7a2 2 0 0 1 3 0l8 8a2 2 0 0 1 0 3l-6 6H10Zm-3-13 11 11m-8 2h12',
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 14q0 1 2 1h8q2 0 2-1l1-14m-9 4v7m4-7v7',
  copy: 'M9 8h10q2 0 2 2v9q0 2-2 2H9q-2 0-2-2v-9q0-2 2-2Zm7-4q0-1-2-1H5q-2 0-2 2v9q0 2 1 2',
  check: 'm4 12 5 5L20 6',
  close: 'M6 6l12 12M6 18 18 6',
  upload: 'M12 15V3M7 8l5-5 5 5M4 15v4q0 2 2 2h12q2 0 2-2v-4'
}

export function icon(name: keyof typeof paths): SVGSVGElement {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('aria-hidden', 'true')
  svg.dataset.icon = name
  const path = document.createElementNS(ns, 'path')
  path.setAttribute('d', paths[name])
  svg.append(path)
  return svg
}

export function initIcons(): void {
  for (const slot of document.querySelectorAll<HTMLSpanElement>('span[data-icon]')) {
    slot.replaceWith(icon(slot.dataset.icon as keyof typeof paths))
  }
}
