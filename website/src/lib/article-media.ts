import type { Element, ElementContent, Root, RootContent } from 'hast';
import type { ArticleMedia } from './articles';
import { SITE_URL } from './site-config';

/** One file in one article folder: no other hosts, no `..`, no encoded characters. */
const MEDIA_ADDRESS = /^\/media\/articles\/[\w-]+\/[\w-]+\.\w+$/;
const LINK_PROTOCOLS = new Set(['http:', 'https:', 'mailto:', 'tel:']);

export function isArticlePhoto(address: string): boolean {
  return MEDIA_ADDRESS.test(address) && !address.endsWith('.mp4');
}

function isElement(node: RootContent, ...names: string[]): node is Element {
  return node.type === 'element' && names.includes(node.tagName);
}

function isBlank(node: RootContent): boolean {
  return (node.type === 'text' && !node.value.trim()) || isElement(node, 'br');
}

function buildMedia(image: Element, media: ArticleMedia): Element[] {
  const src = String(image.properties.src ?? '');
  if (!MEDIA_ADDRESS.test(src)) return [];

  const { alt, title } = image.properties;
  const info = media[src];
  const size = info && {
    width: info.width,
    height: info.height,
    // The width limit in CSS needs the ratio to keep tall media within the screen.
    style: `--media-ratio:${(info.width / info.height).toFixed(4)}`,
  };

  if (!src.endsWith('.mp4')) {
    return [
      {
        type: 'element',
        tagName: 'img',
        properties: { src, alt: alt ?? '', title, ...size, loading: 'lazy', decoding: 'async' },
        children: [],
      },
    ];
  }
  const poster = info?.poster && MEDIA_ADDRESS.test(info.poster) ? info.poster : undefined;
  return [
    {
      type: 'element',
      tagName: 'video',
      properties: {
        src,
        ariaLabel: alt || undefined,
        title,
        ...size,
        poster,
        controls: true,
        preload: 'metadata',
        playsInline: true,
      },
      children: [],
    },
  ];
}

function cleanLink(link: Element): ElementContent[] {
  // A player inside a link is invalid HTML, and an empty link is a trap for the keyboard.
  if (link.children.length === 0 || link.children.some((child) => isElement(child, 'video'))) {
    return link.children;
  }

  const href = String(link.properties.href ?? '');
  // `new URL` alone would take `example.com/page` for a page of this site.
  const url = /^(\/|#|[a-z]+:)/i.test(href) && URL.canParse(href, SITE_URL) ? new URL(href, SITE_URL) : null;
  if (!url || !LINK_PROTOCOLS.has(url.protocol)) {
    return [{ type: 'element', tagName: 'span', properties: {}, children: link.children }];
  }
  if (url.protocol.startsWith('http') && url.host !== new URL(SITE_URL).host) {
    link.properties.rel = ['noopener', 'noreferrer', 'nofollow'];
  }
  return [link];
}

function buildFigure(item: Element): Element {
  const { title, ...properties } = item.properties;
  const caption: ElementContent[] = title
    ? [
        {
          type: 'element',
          tagName: 'figcaption',
          properties: { className: ['ds-caption'] },
          children: [{ type: 'text', value: String(title) }],
        },
      ]
    : [];
  return {
    type: 'element',
    tagName: 'figure',
    properties: {},
    children: [{ ...item, properties }, ...caption],
  };
}

/** Media leave the paragraph and become figures; the text around them stays in paragraphs. */
function splitParagraph(paragraph: Element): Element[] {
  const blocks: Element[] = [];
  let run: Element[] = [];
  let text: ElementContent[] = [];

  const endText = () => {
    while (text.length > 0 && isBlank(text[text.length - 1])) text.pop();
    if (text.length > 0) blocks.push({ ...paragraph, children: text });
    text = [];
  };
  const endRun = () => {
    const figures = run.map(buildFigure);
    if (figures.length > 1) {
      blocks.push({ type: 'element', tagName: 'div', properties: { className: ['media-grid'] }, children: figures });
    } else {
      blocks.push(...figures);
    }
    run = [];
  };

  for (const child of paragraph.children) {
    if (isElement(child, 'img', 'video')) {
      endText();
      run.push(child);
    } else if (!isBlank(child)) {
      endRun();
      text.push(child);
    } else if (text.length > 0) {
      text.push(child);
    }
  }
  endText();
  endRun();
  return blocks;
}

function clean(nodes: RootContent[], media: ArticleMedia): ElementContent[] {
  return nodes.flatMap((node): ElementContent[] => {
    if (node.type === 'text') return [node];
    if (node.type !== 'element') return []; // Raw HTML

    node.children = clean(node.children, media);
    switch (node.tagName) {
      case 'h1': // The page already has one.
        node.tagName = 'h2';
        return [node];
      case 'img':
        return buildMedia(node, media);
      case 'a':
        return cleanLink(node);
      case 'p':
        return splitParagraph(node);
      default:
        return [node];
    }
  });
}

/** Makes Markdown from the backend safe and gives its photos and videos the look of the site. */
export function rehypeArticleMedia(media: ArticleMedia) {
  return (tree: Root) => {
    tree.children = clean(tree.children, media);
  };
}
