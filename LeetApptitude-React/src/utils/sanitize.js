import DOMPurify from 'dompurify';

const SVG_CONFIG = {
  USE_PROFILES: { svg: true, svgFilters: true },
  FORBID_TAGS: ['script', 'foreignObject', 'iframe', 'object', 'embed', 'style'],
  FORBID_ATTR: ['onerror', 'onload', 'onclick', 'onmouseover', 'onfocus', 'onblur'],
};

const KATEX_CONFIG = {
  USE_PROFILES: { html: true, mathMl: true, svg: true },
  FORBID_TAGS: ['script', 'iframe', 'object', 'embed', 'form', 'input', 'textarea', 'select'],
  FORBID_ATTR: ['onerror', 'onload', 'onclick', 'onmouseover', 'onfocus', 'onblur'],
};

/**
 * Sanitize inline SVG chart markup before injecting via dangerouslySetInnerHTML.
 */
export function sanitizeSvg(raw) {
  if (!raw || typeof raw !== 'string') return '';
  return DOMPurify.sanitize(raw, SVG_CONFIG);
}

/**
 * Sanitize KaTeX-rendered HTML/MathML output before injecting via dangerouslySetInnerHTML.
 */
export function sanitizeKatex(raw) {
  if (!raw || typeof raw !== 'string') return '';
  return DOMPurify.sanitize(raw, KATEX_CONFIG);
}
