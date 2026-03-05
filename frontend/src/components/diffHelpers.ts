type DiffOp = 'equal' | 'insert' | 'delete';

interface WordOp {
  op: DiffOp;
  text: string;
}

/**
 * Word‑level LCS diff for plain text.
 */
function diffWords(oldText: string, newText: string): string {
  const splitRegex = /(\s+)/;
  const oldWords = oldText.split(splitRegex);
  const newWords = newText.split(splitRegex);

  const n = oldWords.length;
  const m = newWords.length;
  const dp: number[][] = Array(n+1)
    .fill(0)
    .map(() => Array(m+1).fill(0));

  for (let i = n - 1; i >= 0; --i) {
    for (let j = m - 1; j >= 0; --j) {
      if (oldWords[i] === newWords[j]) {
        dp[i][j] = dp[i+1][j+1] + 1;
      } else {
        dp[i][j] = Math.max(dp[i+1][j], dp[i][j+1]);
      }
    }
  }

  const ops: WordOp[] = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (oldWords[i] === newWords[j]) {
      ops.push({ op: 'equal', text: oldWords[i] });
      i++; j++;
    } else if (dp[i+1][j] >= dp[i][j+1]) {
      ops.push({ op: 'delete', text: oldWords[i++] });
    } else {
      ops.push({ op: 'insert', text: newWords[j++] });
    }
  }
  while (i < n) ops.push({ op: 'delete', text: oldWords[i++] });
  while (j < m) ops.push({ op: 'insert', text: newWords[j++] });

  // merge and wrap
  let html = '';
  for (const {op, text} of ops) {
    if (op === 'equal') {
      html += text;
    } else if (op === 'delete') {
      html += `<del style="background:#fbb6c2;text-decoration:line-through">${text}</del>`;
    } else {
      html += `<ins style="background:#bbf7d0">${text}</ins>`;
    }
  }
  return html;
}

/**
 * Walk two DOM subtrees and produce a diffed DocumentFragment.
 * Filters out purely-whitespace text nodes to align table cells.
 */
function diffChildren(oldEl: Node, newEl: Node): DocumentFragment {
  const frag = document.createDocumentFragment();

  // Filter out text nodes that are only whitespace
  const filter = (node: Node) =>
    !(node.nodeType === Node.TEXT_NODE && !(node.textContent || '').trim());

  const oldKids = Array.from(oldEl.childNodes).filter(filter);
  const newKids = Array.from(newEl.childNodes).filter(filter);
  const max = Math.max(oldKids.length, newKids.length);

  for (let idx = 0; idx < max; idx++) {
    const oldNode = oldKids[idx];
    const newNode = newKids[idx];

    if (oldNode && newNode) {
      // Both exist
      if (
        oldNode.nodeType === Node.TEXT_NODE &&
        newNode.nodeType === Node.TEXT_NODE
      ) {
        // Diff text content inside a span
        const span = document.createElement('span');
        span.innerHTML = diffWords(
          oldNode.textContent || '',
          newNode.textContent || ''
        );
        frag.appendChild(span);

      } else if (
        oldNode.nodeType === Node.ELEMENT_NODE &&
        newNode.nodeType === Node.ELEMENT_NODE &&
        (oldNode as Element).tagName === (newNode as Element).tagName
      ) {
        // Same tag: clone it, recurse its children
        const el = (newNode as Element).cloneNode(false) as Element;
        // copy attributes
        for (let { name, value } of Array.from((newNode as Element).attributes)) {
          el.setAttribute(name, value);
        }
        el.appendChild(diffChildren(oldNode, newNode));
        frag.appendChild(el);

      } else {
        // Structural difference: delete old, insert new
        // Delete
        const d = document.createElement('del');
        d.style.background = '#fbb6c2';
        d.style.textDecoration = 'line-through';
        if (oldNode.nodeType === Node.TEXT_NODE) {
          d.textContent = oldNode.textContent;
        } else {
          d.innerHTML = (oldNode as Element).outerHTML;
        }
        frag.appendChild(d);
        // Insert
        const ins = document.createElement('ins');
        ins.style.background = '#bbf7d0';
        if (newNode.nodeType === Node.TEXT_NODE) {
          ins.textContent = newNode.textContent;
        } else {
          ins.innerHTML = (newNode as Element).outerHTML;
        }
        frag.appendChild(ins);
      }

    } else if (oldNode) {
      // Deleted only
      const d = document.createElement('del');
      d.style.background = '#fbb6c2';
      d.style.textDecoration = 'line-through';
      if (oldNode.nodeType === Node.TEXT_NODE) {
        d.textContent = oldNode.textContent;
      } else {
        d.innerHTML = (oldNode as Element).outerHTML;
      }
      frag.appendChild(d);

    } else if (newNode) {
      // Inserted only
      const ins = document.createElement('ins');
      ins.style.background = '#bbf7d0';
      if (newNode.nodeType === Node.TEXT_NODE) {
        ins.textContent = newNode.textContent;
      } else {
        ins.innerHTML = (newNode as Element).outerHTML;
      }
      frag.appendChild(ins);
    }
  }

  return frag;
}

/**
 * Public API: diff two HTML blobs, preserving table structure
 * and highlighting changes inside each cell.
 */
export function diffHtmlTree(oldHtml: string, newHtml: string): string {
  const parser = new DOMParser();
  const oldDoc = parser.parseFromString(oldHtml, 'text/html');
  const newDoc = parser.parseFromString(newHtml, 'text/html');

  const diffFragment = diffChildren(oldDoc.body, newDoc.body);
  // Serialize fragment to HTML
  const container = document.createElement('div');
  container.appendChild(diffFragment);
  return container.innerHTML;
}
