/**
 * Markdown tối thiểu cho câu trả lời của LLM: đoạn, danh sách, bảng, tiêu đề, **đậm**. Hàm thuần.
 * Không dựng HTML từ chuỗi: component tự tạo phần tử React nên nội dung lạ luôn là chữ.
 */

export type Inline = { text: string; bold?: boolean };
export type Item = { inline: Inline[]; sub?: Inline[][] };
export type Block =
  | { kind: 'p'; inline: Inline[] }
  | { kind: 'h'; inline: Inline[] }
  | { kind: 'ul' | 'ol'; items: Item[] }
  | { kind: 'table'; head: Inline[][]; rows: Inline[][][] };

/** Dấu ** chưa đóng (đang stream) được bỏ, phần chữ sau nó coi là đậm. */
export function parseInline(text: string): Inline[] {
  return text.split('**').flatMap((piece, i): Inline[] => (piece ? [i % 2 ? { text: piece, bold: true } : { text: piece }] : []));
}

/** Các ô của một dòng "| a | b |"; null nếu là dòng kẻ "| --- | --- |". */
function cells(line: string): Inline[][] | null {
  const parts = line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim());
  return parts.every(c => /^:?-*:?$/.test(c)) ? null : parts.map(parseInline);
}

export function parseBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  let para: string[] = [];
  const flush = () => {
    if (para.length) blocks.push({ kind: 'p', inline: parseInline(para.join('\n')) });
    para = [];
  };
  for (const raw of text.split('\n')) {
    const line = raw.trimEnd();
    if (!line.trim()) { flush(); continue; }
    if (/^\s*\|/.test(line)) {
      // Dòng đầu là tiêu đề bảng, các dòng sau bù cho đủ số cột (LLM có khi viết thiếu một ô).
      flush();
      const row = cells(line);
      const last = blocks[blocks.length - 1];
      if (last?.kind === 'table') {
        if (row) last.rows.push(last.head.map((_, i) => row[i] ?? []));
      } else if (row) blocks.push({ kind: 'table', head: row, rows: [] });
      continue;
    }
    const head = line.match(/^#{1,6}\s+(.*)$/);
    const item = line.match(/^(\s*)(?:([-*•])|(\d{1,2})[.)])\s+(.*)$/);
    if (head) {
      flush();
      blocks.push({ kind: 'h', inline: parseInline(head[1].replace(/\*\*/g, '')) });
    } else if (item) {
      flush();
      const inline = parseInline(item[4]);
      const last = blocks[blocks.length - 1];
      const list = last && (last.kind === 'ul' || last.kind === 'ol') ? last : null;
      if (list && item[1].length >= 2) {
        const parent = list.items[list.items.length - 1];
        (parent.sub ??= []).push(inline);
      } else if (list && (list.kind === 'ol') === !!item[3]) list.items.push({ inline });
      else blocks.push({ kind: item[3] ? 'ol' : 'ul', items: [{ inline }] });
    } else para.push(line.trimStart());
  }
  flush();
  return blocks;
}
