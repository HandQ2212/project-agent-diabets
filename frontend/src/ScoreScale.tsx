/** Thang 0–1 của điểm mô hình, vạch ngưỡng và vị trí điểm. Dùng trong chat và trang Đánh giá mô hình. */
import React from 'react';

const vn = (v: number, d = 2) => v.toLocaleString('vi-VN', { minimumFractionDigits: d, maximumFractionDigits: d });

export function ScoreScale({ score, threshold, digits = 2 }: { score: number; threshold: number; digits?: number }) {
  const at = (v: number) => `${Math.min(100, Math.max(0, v * 100))}%`;
  const over = score >= threshold;
  return (
    <div className={`scale ${over ? 'scale-over' : ''}`} role="img" aria-label={`Điểm ${vn(score, digits)} trên thang 0 đến 1, ngưỡng ${vn(threshold)}`}>
      <div className="scale-value" style={{ '--at': at(score) } as React.CSSProperties}>{vn(score, digits)}</div>
      <div className="scale-track">
        <span className="scale-zone" style={{ left: at(threshold) }} />
        <span className="scale-dot" style={{ left: at(score) }} />
        <span className="scale-cut" style={{ left: at(threshold) }} />
      </div>
      <div className="scale-foot"><span>0</span><span className="scale-cut-label" style={{ left: at(threshold) }}>ngưỡng {vn(threshold)}</span><span>1</span></div>
    </div>
  );
}
