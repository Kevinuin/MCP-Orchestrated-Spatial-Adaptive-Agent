import type { SpatialResult } from "../types";

export function SpatialTable({ spatial }: { spatial: SpatialResult }) {
  if (!spatial.rows.length && !spatial.matched_count) return null;

  return <section className="spatial-block" aria-label="地块指标">
    <div className="spatial-head">
      <strong>地块指标</strong>
      <span className="spatial-meta">数据版本 {spatial.dataset_version || "未知"} · 截面 {spatial.as_of || "未知"}</span>
    </div>
    <div className="spatial-scroll">
      <table className="spatial-table">
        <thead><tr><th>地块</th><th>区县</th><th>面积(㎡)</th><th>绿地率</th><th>容积率</th><th>用地</th></tr></thead>
        <tbody>
          {spatial.rows.map((row) => <tr key={row.plot_id}>
            <td className="mono">{row.plot_id}</td>
            <td>{row.district}</td>
            <td className="mono">{row.area_m2.toFixed(2)}</td>
            <td className="mono">{(row.green_ratio * 100).toFixed(1)}%</td>
            <td className="mono">{row.far.toFixed(2)}</td>
            <td className="mono">{row.land_use}</td>
          </tr>)}
        </tbody>
      </table>
    </div>
    <p className="spatial-foot">
      共 {spatial.matched_count} 个地块，展示 {spatial.returned_count} 个
      {spatial.truncated ? "（已截断，可缩小条件再查）" : ""}
    </p>
  </section>;
}
