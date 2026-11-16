/** Trang khung cho tính năng chưa xây: nói rõ sẽ có gì để không bị hiểu nhầm là đã hoạt động. */
export function Placeholder({ title, intro, items, phase }: { title: string; intro: string; items: string[]; phase: string }) {
  return (
    <section className="page">
      <p className="eyebrow">{phase}</p>
      <h1>{title}</h1>
      <p className="lead">{intro}</p>
      <div className="card">
        <h2>Dự kiến gồm</h2>
        <ul>{items.map(i => <li key={i}>{i}</li>)}</ul>
      </div>
      <p className="muted small">Tính năng chưa được triển khai trên nhánh này.</p>
    </section>
  );
}
