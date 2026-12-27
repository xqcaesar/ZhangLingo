export function platformSvg(plat) {
  const s = (bg, inner) =>
    '<svg aria-hidden="true" viewBox="0 0 40 40" xmlns="http://www.w3.org/2000/svg"><rect width="40" height="40" rx="11" fill="' +
    bg +
    '"/>' +
    inner +
    '</svg>';
  switch (plat) {
    case 'telegram':
      return s(
        '#209BD8',
        '<path d="M8 19l22-9q3-1 2 3l-4 17q-.5 2-3 1l-7-5 8-10-12 8-6-2q-3-1 0-3Z" fill="white"/>',
      );
    case 'lemmy':
      return s(
        '#394d5a',
        '<g stroke="white" stroke-width="2" fill="none"><circle cx="10" cy="14" r="5"/><circle cx="30" cy="14" r="5"/><ellipse cx="20" cy="22" rx="12" ry="10" fill="#394d5a"/><path d="M14 20h3m6 0h3m-8 5h4"/></g>',
      );
    case 'douyin':
      return s(
        '#161823',
        '<path d="M23.5 10.5v13.2a5.5 5.5 0 1 1-4-5.3v3a2.6 2.6 0 1 0 1.4 2.3V10.5h2.6c.4 2.4 2.1 4.2 4.5 4.5v2.7a7 7 0 0 1-4.5-1.6z" fill="#25F4EE" transform="translate(-1.2,-0.8)"/>' +
          '<path d="M23.5 10.5v13.2a5.5 5.5 0 1 1-4-5.3v3a2.6 2.6 0 1 0 1.4 2.3V10.5h2.6c.4 2.4 2.1 4.2 4.5 4.5v2.7a7 7 0 0 1-4.5-1.6z" fill="#FE2C55" transform="translate(1.2,0.8)"/>' +
          '<path d="M23.5 10.5v13.2a5.5 5.5 0 1 1-4-5.3v3a2.6 2.6 0 1 0 1.4 2.3V10.5h2.6c.4 2.4 2.1 4.2 4.5 4.5v2.7a7 7 0 0 1-4.5-1.6z" fill="#FFFFFF"/>',
      );
    case 'tiktok':
      return s(
        '#0F172A',
        '<path d="M23.8 10v13.4a5.6 5.6 0 1 1-4.1-5.4v3.1a2.6 2.6 0 1 0 1.5 2.3V10h2.6c.5 2.6 2.2 4.4 4.7 4.8v2.8a7.2 7.2 0 0 1-4.7-1.7z" fill="#00F2EA" transform="translate(-1.3,-1)"/>' +
          '<path d="M23.8 10v13.4a5.6 5.6 0 1 1-4.1-5.4v3.1a2.6 2.6 0 1 0 1.5 2.3V10h2.6c.5 2.6 2.2 4.4 4.7 4.8v2.8a7.2 7.2 0 0 1-4.7-1.7z" fill="#FF0050" transform="translate(1.3,1)"/>' +
          '<path d="M23.8 10v13.4a5.6 5.6 0 1 1-4.1-5.4v3.1a2.6 2.6 0 1 0 1.5 2.3V10h2.6c.5 2.6 2.2 4.4 4.7 4.8v2.8a7.2 7.2 0 0 1-4.7-1.7z" fill="#FFFFFF"/>',
      );
    case 'x':
      return s(
        '#0F1419',
        '<path d="M11.5 11h4.6l4.6 6.5L26 11h2.8l-6.6 7.9L29.5 29h-4.6l-5-7-5.9 7h-2.8l7.2-8.5zM15.1 13l10.6 14h1.4L16.5 13z" fill="#FFFFFF"/>',
      );
    case 'weibo':
      return s(
        '#E6162D',
        '<ellipse cx="18.5" cy="23.5" rx="9" ry="6.2" fill="#FFFFFF"/>' +
          '<circle cx="17.8" cy="23.8" r="3.4" fill="#1E293B"/><circle cx="16.8" cy="22.8" r="1.2" fill="#FFFFFF"/>' +
          '<path d="M24 12.5c3.8 0 6.8 3 6.8 6.8M24.2 16c2 0 3.6 1.6 3.6 3.6" fill="none" stroke="#FFC800" stroke-width="2.4" stroke-linecap="round"/>',
      );
    case 'zhihu':
      return s(
        '#0066FF',
        '<text x="20" y="26.5" text-anchor="middle" fill="#FFFFFF" font-family="Nunito,Microsoft YaHei UI,sans-serif" font-size="18.5" font-weight="900">知</text>',
      );
    case 'bilibili':
      return s(
        '#FB7299',
        '<path d="M15 10l3.5 3.8M25 10l-3.5 3.8" stroke="#FFFFFF" stroke-width="2.3" stroke-linecap="round"/>' +
          '<rect x="9.5" y="13.5" width="21" height="15.5" rx="4.5" fill="#FFFFFF"/>' +
          '<rect x="14.5" y="19" width="2.6" height="4.5" rx="1.3" fill="#FB7299"/>' +
          '<rect x="22.9" y="19" width="2.6" height="4.5" rx="1.3" fill="#FB7299"/>',
      );
    case 'kuaishou':
      return s(
        '#FF5000',
        '<circle cx="15" cy="15.5" r="4" fill="#FFFFFF"/><circle cx="24" cy="15.5" r="4" fill="#FFFFFF"/>' +
          '<rect x="11.5" y="20" width="15" height="9.5" rx="3" fill="#FFFFFF"/>' +
          '<path d="M26.5 22.5l4.2-2.2v8.4l-4.2-2.2z" fill="#FFFFFF"/>',
      );
    case 'tieba':
      return s(
        '#3385FF',
        '<circle cx="14.5" cy="15.5" r="2.7" fill="#FFFFFF"/><circle cx="20" cy="13.5" r="2.7" fill="#FFFFFF"/><circle cx="25.5" cy="15.5" r="2.7" fill="#FFFFFF"/>' +
          '<path d="M13 23.5c0-3.5 3.2-6 7-6s7 2.5 7 6c0 2.8-2.2 4.5-7 4.5s-7-1.7-7-4.5z" fill="#FFFFFF"/>',
      );
    case 'baidu':
      return s(
        '#2932E1',
        '<circle cx="14.5" cy="15.5" r="2.6" fill="#FFFFFF"/><circle cx="20" cy="13.2" r="2.6" fill="#FFFFFF"/><circle cx="25.5" cy="15.5" r="2.6" fill="#FFFFFF"/>' +
          '<path d="M13.2 23.5c0-3.3 3-5.8 6.8-5.8s6.8 2.5 6.8 5.8c0 2.7-2.2 4.4-6.8 4.4s-6.8-1.7-6.8-4.4z" fill="#FFFFFF"/>',
      );
    case 'toutiao':
      return s(
        '#F85959',
        '<rect x="10" y="12" width="20" height="4" rx="2" fill="#FFFFFF"/>' +
          '<rect x="10" y="18.5" width="13" height="3.5" rx="1.75" fill="#FFE0E0"/>' +
          '<rect x="10" y="24.5" width="17" height="3.5" rx="1.75" fill="#FFE0E0"/>' +
          '<circle cx="27.5" cy="20.2" r="2.4" fill="#FFC800"/>',
      );
    case 'bluesky':
      return s(
        '#0085FF',
        '<path d="M20 20.8c-2.2-4.2-6.7-7.8-9.5-7.8-1.4 0-2 .9-1.8 2.6.2 1.8 1.4 6.6 2.8 7.9 1.3 1.2 3.3 1 5.1.5-2.6.8-4.5 2.4-3.2 4.4 1.4 2.1 4.4.4 6.6-3.2 2.2 3.6 5.2 5.3 6.6 3.2 1.3-2-.6-3.6-3.2-4.4 1.8.5 3.8.7 5.1-.5 1.4-1.3 2.6-6.1 2.8-7.9.2-1.7-.4-2.6-1.8-2.6-2.8 0-7.3 3.6-9.5 7.8z" fill="#FFFFFF"/>',
      );
    case 'mastodon':
      return s(
        '#6364FF',
        '<path d="M11 16c0-4 2.8-6 9-6s9 2 9 6v6.5c0 3.5-2.6 5.5-7 5.5h-4l-4 3v-3c-2-.4-3-2-3-5.5V16z" fill="#FFFFFF"/>' +
          '<path d="M15.5 23v-6.5l4.5 4.2 4.5-4.2V23" fill="none" stroke="#6364FF" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
      );
    case 'hn':
      return s(
        '#FF6600',
        '<path d="M13 11.5l7 10.2 7-10.2h-3.4L20 17.6l-3.6-6.1zM18.4 21v8h3.2v-8z" fill="#FFFFFF"/>',
      );
    case 'reddit':
      return s(
        '#FF4500',
        '<circle cx="20" cy="22.5" r="8.2" fill="#FFFFFF"/>' +
          '<circle cx="17" cy="22" r="1.7" fill="#FF4500"/><circle cx="23" cy="22" r="1.7" fill="#FF4500"/>' +
          '<path d="M16.8 25.8c1.5 1.4 4.9 1.4 6.4 0" fill="none" stroke="#FF4500" stroke-width="1.8" stroke-linecap="round"/>' +
          '<path d="M20 14.5l2.5-4.5 4.2 1" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' +
          '<circle cx="27.5" cy="11.2" r="2" fill="#FFFFFF"/>',
      );
    case 'youtube':
      return s('#FF0000', '<path d="M16.5 13.5l11.5 6.5-11.5 6.5z" fill="#FFFFFF"/>');
    case 'japan':
      return s(
        '#FFF1F2',
        '<rect width="40" height="40" rx="11" fill="none" stroke="#FECDD3" stroke-width="2"/>' +
          '<circle cx="20" cy="18.5" r="7.5" fill="#E11D48"/>' +
          '<path d="M10 29c3.5-2.2 6.5 2.2 10 0s6.5 2.2 10 0" fill="none" stroke="#0284C7" stroke-width="2.6" stroke-linecap="round"/>',
      );
    case 'trends':
      return s(
        '#10B981',
        '<path d="M10.5 26.5l6.8-6.8 4.4 4.4 7.8-8.6" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>' +
          '<path d="M24 15.5h5.5V21" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
      );
    case 'usgs':
      return s(
        '#F59E0B',
        '<path d="M8 21h5l2.8-8 3.6 15 3.6-12 2.5 5H32" fill="none" stroke="#FFFFFF" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>',
      );
    default:
      return s(
        '#334155',
        '<path d="M20 9.5l10 4.5v7.5c0 5.6-4.1 10-10 11.5-5.9-1.5-10-5.9-10-11.5V14l10-4.5z" fill="#FFFFFF" opacity="0.16"/>' +
          '<rect x="12" y="13" width="16" height="3.2" rx="1.6" fill="#FFFFFF"/>' +
          '<rect x="12" y="18.5" width="11" height="2.8" rx="1.4" fill="#CBD5E1"/>' +
          '<rect x="12" y="23.5" width="14" height="2.8" rx="1.4" fill="#CBD5E1"/>',
      );
  }
}
