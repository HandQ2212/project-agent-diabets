/** Câu trả lời đã định dạng: đoạn, danh sách, bảng, chữ đậm. */
import React from 'react';
import { parseBlocks, type Inline } from './richText.ts';

const inline = (parts: Inline[]) => parts.map((p, i) =>
  p.bold ? <strong key={i}>{p.text}</strong> : <React.Fragment key={i}>{p.text}</React.Fragment>);

export function AnswerText({ text }: { text: string }) {
  return (
    <div className="chat-text rich">
      {parseBlocks(text).map((b, i) => {
        if (b.kind === 'p') return <p key={i}>{inline(b.inline)}</p>;
        if (b.kind === 'h') return <h3 key={i}>{inline(b.inline)}</h3>;
        if (b.kind === 'table') return (
          <div key={i} className="table-scroll" tabIndex={0} role="group" aria-label="Bảng trong câu trả lời">
            <table>
              <thead><tr>{b.head.map((c, j) => c.length ? <th key={j} scope="col">{inline(c)}</th> : <td key={j} />)}</tr></thead>
              <tbody>{b.rows.map((r, j) => (
                <tr key={j}>{r.map((c, k) => k ? <td key={k}>{inline(c)}</td> : <th key={k} scope="row">{inline(c)}</th>)}</tr>
              ))}</tbody>
            </table>
          </div>
        );
        const List = b.kind;
        return (
          <List key={i}>
            {b.items.map((it, j) => (
              <li key={j}>{inline(it.inline)}{it.sub && <ul>{it.sub.map((s, k) => <li key={k}>{inline(s)}</li>)}</ul>}</li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
