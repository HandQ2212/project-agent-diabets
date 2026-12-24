/** Tài liệu mà câu trả lời đã đọc. Nằm trong "Các bước xử lý", trừ khi chỉ có trang web chưa duyệt để người dùng tự đọc. */
import React from 'react';
import type { Source } from './types';
import { t, relLabel, type CopyKey } from './copy.ts';
import { safeHref } from './format.ts';
import { groupSources, type SourceItem } from './sourceGrouping.ts';

const TITLES: Record<string, CopyKey> = {
  reviewed: 'src.group.reviewed', graph: 'src.group.graph', tool: 'src.group.tool', web: 'src.group.web'
};

function Item({ item }: { item: SourceItem }) {
  const { url, text, facts } = item.source;
  const href = safeHref(url);
  return (
    <li>
      {href ? <a href={href} target="_blank" rel="noreferrer">{item.title}<span className="sr-only"> {t('src.newTab')}</span></a> : item.title}
      {!!text && <p>{text}</p>}
      {!!facts?.length && (
        <ul>{facts.map((f, i) => (
          <li key={i}>{f.from} → {relLabel(f.type).toLowerCase()} → {f.to}{f.threshold ? ` (${f.threshold})` : ''}</li>
        ))}</ul>
      )}
    </li>
  );
}

export function SourceGroups({ sources }: { sources: Source[] }) {
  return (
    <>
      {groupSources(sources).map(g => (
        <section key={g.kind} className="read-list">
          <h4>{t(TITLES[g.kind])}</h4>
          <ul>{g.items.filter(it => it.sameAs === undefined).map(it => <Item key={it.n} item={it} />)}</ul>
        </section>
      ))}
    </>
  );
}
