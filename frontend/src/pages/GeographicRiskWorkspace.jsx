import { useMemo, useState } from 'react'
import MapView from '../components/MapView'
import './GeographicRiskWorkspace.css'

export default function GeographicRiskWorkspace({ reports = [], onOpen }) {
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState('')
  const [priority, setPriority] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [selectedCell, setSelectedCell] = useState(null)
  const filtered = useMemo(() => reports.filter((report) => {
    if (report.latitude == null || report.longitude == null || !Number.isFinite(Number(report.latitude)) || !Number.isFinite(Number(report.longitude))) return false
    if (category && report.category !== category) return false
    if (status && report.status !== status) return false
    if (priority && report.priority !== priority) return false
    const date = new Date(report.created_at)
    if (from && date < new Date(`${from}T00:00:00`)) return false
    if (to && date > new Date(`${to}T23:59:59.999`)) return false
    return true
  }), [reports, category, status, priority, from, to])
  const hotspots = useMemo(() => {
    const cells = new Map()
    filtered.forEach((report) => {
      const lat = Number(report.latitude), lon = Number(report.longitude)
      const key = `${Math.floor(lat / .01)}:${Math.floor(lon / .01)}`
      if (!cells.has(key)) cells.set(key, { latitudes: [], longitudes: [], reports: [] })
      const cell = cells.get(key)
      cell.latitudes.push(lat); cell.longitudes.push(lon); cell.reports.push(report)
    })
    return [...cells.values()].map((cell, index) => {
      const high = cell.reports.filter((report) => report.priority === 'high').length
      const score = cell.reports.length + high * 2
      return {
        id: index,
        latitude: cell.latitudes.reduce((sum, value) => sum + value, 0) / cell.latitudes.length,
        longitude: cell.longitudes.reduce((sum, value) => sum + value, 0) / cell.longitudes.length,
        count: cell.reports.length,
        high_priority_count: high,
        dominant_category: mostCommon(cell.reports.map((report) => report.category)),
        risk_score: score,
        radius: Math.min(38, 9 + score * 3),
        fillColor: score >= 10 ? '#DC2626' : score >= 5 ? '#F59E0B' : '#2563EB',
        reports: cell.reports,
      }
    }).sort((a, b) => b.risk_score - a.risk_score)
  }, [filtered])
  const categories = [...new Set(reports.map((report) => report.category).filter(Boolean))].sort()
  const statuses = [...new Set(reports.map((report) => report.status).filter(Boolean))].sort()
  const center = hotspots.length ? [hotspots[0].latitude, hotspots[0].longitude] : [12.88, 74.84]

  return <div className="risk-workspace">
    <header><span>GEOGRAPHIC REPORT ANALYTICS</span><h2>Report concentration heatmap</h2><p>Explore clusters derived from persisted report coordinates and filter them by category, status, priority, and date.</p></header>
    <div className="risk-filters"><label>Category<select value={category} onChange={(event) => setCategory(event.target.value)}><option value="">All categories</option>{categories.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></label><label>Status<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">All statuses</option>{statuses.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></label><label>Priority<select value={priority} onChange={(event) => setPriority(event.target.value)}><option value="">All priorities</option>{['high', 'medium', 'low'].map((value) => <option key={value} value={value}>{value}</option>)}</select></label><label>From<input type="date" value={from} onChange={(event) => setFrom(event.target.value)}/></label><label>To<input type="date" value={to} onChange={(event) => setTo(event.target.value)}/></label><button onClick={() => { setCategory(''); setStatus(''); setPriority(''); setFrom(''); setTo('') }}>Clear filters</button></div>
    <div className="risk-summary"><b>{filtered.length}</b><span>geolocated reports in filter</span><b>{hotspots.length}</b><span>coordinate clusters</span><small>Cell size ≈ 1.1 km north–south; visualization summarizes reports and is not a forecast.</small></div>
    {hotspots.length ? <MapView center={center} zoom={11} maxZoom={17} hotspots={hotspots} onHotspotClick={setSelectedCell} onReportClick={onOpen} height="min(65vh, 620px)"/> : <div className="risk-empty"><b>No geolocated reports match these filters.</b><span>Adjust the filters or wait for reports with valid coordinates.</span></div>}
    <div className="risk-legend"><span><i className="risk-blue"/>Lower report density</span><span><i className="risk-orange"/>Moderate density or high priority</span><span><i className="risk-red"/>Higher concentration</span></div>
    {selectedCell && <p className="risk-selected" role="status">Cluster at {selectedCell.latitude.toFixed(4)}, {selectedCell.longitude.toFixed(4)} contains {selectedCell.count} reports, including {selectedCell.high_priority_count} high-priority reports.</p>}
  </div>
}

function mostCommon(values) {
  const counts = new Map()
  values.forEach((value) => counts.set(value, (counts.get(value) || 0) + 1))
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || 'other'
}
