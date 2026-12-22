import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import MapView from '../components/MapView'
import { api } from '../services/api'
import './MapSelectionPanel.css'

const MAPS = [
  ['street', 'Standard Street Map', 'OpenStreetMap streets with real report markers.'],
  ['natural', 'Satellite Natural Color Map', 'Sentinel‑2 B4/B3/B2 surface reflectance composite.'],
  ['comparison', 'Satellite Before-and-After Comparison', 'Synchronized Sentinel‑2 composites and NDVI change for the selected date ranges.'],
  ['ndvi', 'NDVI Vegetation Map', 'After-period Sentinel‑2 vegetation index, not a cause classification.'],
  ['sentinel1', 'Sentinel‑1 SAR Radar Map', 'Real Sentinel‑1 IW VV backscatter composite; surface context only.'],
  ['water', 'Water Detection Map', 'Sentinel‑2 MNDWI index where suitable observations are available.'],
  ['pipeline', 'Water Utility Infrastructure Map', 'Imported pipeline and utility-asset features with report-distance context.'],
  ['dumping', 'Illegal Waste Dumping Hotspot Map', 'Clusters of submitted waste/garbage reports, not satellite-confirmed dumps.'],
  ['heatmap', 'Geographic Incident Heatmap', 'Clusters of submitted incident coordinates.'],
  ['evidence', 'High-Resolution Evidence Map', 'Report locations with uploaded photos/documents; no aerial/drone imagery source is configured.'],
]

const RECOMMENDATIONS = {
  water_leakage: [
    ['street', 'Use streets and reported leak markers to orient field inspection.'],
    ['pipeline', 'Compare a leakage report location with real imported utility network data.'],
    ['sentinel1', 'SAR backscatter can show surface-condition context, but cannot resolve underground pipes.'],
    ['water', 'MNDWI highlights water-like surface reflectance where cloud-free Sentinel‑2 data exists.'],
    ['comparison', 'Use before/after imagery to review surface change alongside field evidence.'],
  ],
  illegal_waste: [
    ['natural', 'Natural-color Sentinel‑2 imagery provides broad land-surface context.'],
    ['comparison', 'Before/after imagery can reveal surface change, but not its cause.'],
    ['dumping', 'Reported garbage locations show where submitted cases cluster.'],
    ['ndvi', 'NDVI describes vegetation response; it does not identify dumped waste.'],
    ['heatmap', 'The incident heatmap includes all geolocated submitted reports.'],
    ['evidence', 'Open report locations to inspect citizen-uploaded photos and documents.'],
  ],
  environmental_change: [
    ['ndvi', 'Compare vegetation-index response during the selected after period.'],
    ['comparison', 'Review natural-color images and signed NDVI change together.'],
    ['heatmap', 'Use report density to find areas with repeated submitted incidents.'],
  ],
}

export default function MapSelectionPanel({ reports = [], center, result, form, onOpenReport, onSelectLocation }) {
  const [detectionType, setDetectionType] = useState('water_leakage')
  const [mapMode, setMapMode] = useState('street')
  const [mapViewport, setMapViewport] = useState(() => ({ center: center || [19.076, 72.8777], zoom: 13 }))
  const previousExternalCenter = useRef(center)
  const [opacity, setOpacity] = useState(82)
  const [radar, setRadar] = useState(null)
  const [radarLoading, setRadarLoading] = useState(false)
  const [radarError, setRadarError] = useState('')
  const [recentS2, setRecentS2] = useState(null)
  const [s2Loading, setS2Loading] = useState(false)
  const [s2Error, setS2Error] = useState('')
  const [infrastructure, setInfrastructure] = useState([])
  const [enabledInfrastructure, setEnabledInfrastructure] = useState([])
  const [infrastructureError, setInfrastructureError] = useState('')
  const [infrastructureBusy, setInfrastructureBusy] = useState(false)
  const [infrastructureDraft, setInfrastructureDraft] = useState(null)
  const [crsConfirmed, setCrsConfirmed] = useState(false)
  const [infrastructureValidation, setInfrastructureValidation] = useState(null)
  const [infrastructureNotice, setInfrastructureNotice] = useState('')

  useEffect(() => {
    if (!center) return
    const previous = previousExternalCenter.current
    if (!previous || previous[0] !== center[0] || previous[1] !== center[1]) {
      setMapViewport((viewport) => ({ ...viewport, center }))
    }
    previousExternalCenter.current = center
  }, [center?.[0], center?.[1]])

  const updateMapViewport = useCallback(({ center: nextCenter, zoom }) => {
    setMapViewport((current) => {
      if (Math.abs(current.center[0] - nextCenter[0]) < 1e-7 && Math.abs(current.center[1] - nextCenter[1]) < 1e-7 && current.zoom === zoom) return current
      return { center: nextCenter, zoom }
    })
  }, [])
  const viewCenter = mapViewport.center

  useEffect(() => { api.getUtilityInfrastructure().then((items) => { setInfrastructure(items); setEnabledInfrastructure(items.filter((item) => item.active && item.crs === 'EPSG:4326').map((item) => item.id)) }).catch((error) => setInfrastructureError(error.message || 'Infrastructure layer is unavailable.')) }, [])
  const selectInfrastructureFile = async (file) => {
    if (!file) return
    setInfrastructureError(''); setInfrastructureNotice(''); setInfrastructureValidation(null); setCrsConfirmed(false)
    try {
      if (!/\.(geojson|json)$/i.test(file.name)) throw new Error('Choose a .geojson or .json file.')
      const geojson = JSON.parse(await file.text())
      if (!geojson || typeof geojson !== 'object') throw new Error('The selected file does not contain a GeoJSON object.')
      setInfrastructureDraft({ file, geojson, name: file.name.replace(/\.(geojson|json)$/i, '') })
    } catch (error) { setInfrastructureDraft(null); setInfrastructureError(error.message || 'Could not read this GeoJSON file.') }
  }
  const validateInfrastructure = async () => {
    if (!infrastructureDraft || !crsConfirmed) return
    setInfrastructureBusy(true); setInfrastructureError(''); setInfrastructureNotice('')
    try {
      const summary = await api.validateUtilityInfrastructure({ name: infrastructureDraft.name, source: infrastructureDraft.file.name, geojson: infrastructureDraft.geojson, crs_confirmed: true })
      setInfrastructureValidation(summary)
      setInfrastructureNotice('Validation passed: ' + summary.feature_count + ' real GeoJSON features; CRS ' + summary.crs + '.')
    } catch (error) { setInfrastructureValidation(null); setInfrastructureError(error.message || 'GeoJSON validation failed.') }
    finally { setInfrastructureBusy(false) }
  }
  const importInfrastructure = async () => {
    if (!infrastructureDraft || !infrastructureValidation) return
    setInfrastructureBusy(true); setInfrastructureError(''); setInfrastructureNotice('Importing the validated utility dataset…')
    try {
      const saved = await api.importUtilityInfrastructure({ name: infrastructureDraft.name, source: infrastructureDraft.file.name, geojson: infrastructureDraft.geojson, crs_confirmed: true })
      setInfrastructure((items) => [saved, ...items])
      setEnabledInfrastructure((items) => [...items, saved.id])
      setInfrastructureDraft(null); setInfrastructureValidation(null); setCrsConfirmed(false)
      setInfrastructureNotice('Utility network loaded successfully. ' + saved.name + ': ' + saved.feature_count + ' features, ' + saved.crs + '.')
    } catch (error) { setInfrastructureError(error.message || 'Could not import this GeoJSON file.'); setInfrastructureNotice('') }
    finally { setInfrastructureBusy(false) }
  }
  const toggleInfrastructure = async (dataset) => {
    try {
      const updated = await api.setUtilityInfrastructureActive(dataset.id, !dataset.active)
      setInfrastructure((items) => items.map((item) => item.id === dataset.id ? { ...item, active: updated.active } : item))
      setEnabledInfrastructure((items) => updated.active ? [...new Set([...items, dataset.id])] : items.filter((id) => id !== dataset.id))
      setInfrastructureError('')
    } catch (error) { setInfrastructureError(error.message || 'Could not update this dataset layer.') }
  }
  const deactivateInfrastructure = async (dataset) => {
    try {
      await api.deleteUtilityInfrastructure(dataset.id)
      setInfrastructure((items) => items.map((item) => item.id === dataset.id ? { ...item, active: false } : item))
      setEnabledInfrastructure((items) => items.filter((id) => id !== dataset.id))
      setInfrastructureNotice('Dataset deactivated. Stored source records were retained for audit history.')
    } catch (error) { setInfrastructureError(error.message || 'Could not deactivate this dataset.') }
  }

  const locatedReports = useMemo(() => reports.filter((report) => report.latitude != null && report.longitude != null && Number.isFinite(Number(report.latitude)) && Number.isFinite(Number(report.longitude))), [reports])
  const wasteReports = useMemo(() => locatedReports.filter((report) => report.category === 'garbage' || /dump|waste|litter|rubbish|trash/i.test(`${report.title || ''} ${report.description || ''}`)), [locatedReports])
  const waterReports = useMemo(() => locatedReports.filter((report) => ['water_leakage', 'drainage'].includes(report.category) || /leak|burst pipe|water pipe/i.test(`${report.title || ''} ${report.description || ''}`)), [locatedReports])
  const recommendations = RECOMMENDATIONS[detectionType]
  const reportLayer = detectionType === 'water_leakage' ? waterReports : detectionType === 'illegal_waste' ? wasteReports : locatedReports
  const verifiedInfrastructure = infrastructure.filter((layer) => layer.active && layer.crs === 'EPSG:4326')

  useEffect(() => {
    if (mapMode !== 'sentinel1' || !form?.after_start || !form?.after_end) return undefined
    let current = true
    setRadarLoading(true)
    setRadar(null)
    setRadarError('')
    api.getGeeSentinel1({ lat: center[0], lon: center[1], radius_m: Number(form.radius_m), start_date: form.after_start, end_date: form.after_end })
      .then((data) => { if (current) data.available ? setRadar(data) : setRadarError(data.message || 'Sentinel‑1 observations are unavailable for this range.') })
      .catch((error) => { if (current) setRadarError(error.message || 'Could not reach the Sentinel‑1 service.') })
      .finally(() => { if (current) setRadarLoading(false) })
    return () => { current = false }
  }, [mapMode, center[0], center[1], form?.radius_m, form?.after_start, form?.after_end])

  useEffect(() => {
    if (!['natural', 'water'].includes(mapMode) || result?.available) return undefined
    let current = true
    const radius = Math.max(1000, Math.min(50000, Number(form?.radius_m) || 25000))
    setS2Loading(true); setRecentS2(null); setS2Error('')
    api.getGeeOverlay(center[0], center[1], radius)
      .then((data) => { if (current) data.available ? setRecentS2(data) : setS2Error(data.message || 'Recent Sentinel-2 imagery is unavailable at this location.') })
      .catch((error) => { if (current) setS2Error(error.message || 'Could not reach the Sentinel-2 service.') })
      .finally(() => { if (current) setS2Loading(false) })
    return () => { current = false }
  }, [mapMode, center[0], center[1], form?.radius_m, result?.available])

  const cells = (items) => makeCells(items)
  const markersFor = (items) => items.map((report) => ({
    id: `report-${report.id}`, lat: Number(report.latitude), lng: Number(report.longitude),
    statusColor: ['resolved', 'confirmed_fault'].includes(report.status) ? '#16A34A' : report.priority === 'high' ? '#F97316' : ['water_leakage', 'drainage'].includes(report.category) ? '#2563EB' : ['garbage', 'illegal_dumping', 'waste_dumping'].includes(report.category) ? '#DC2626' : report.status === 'rejected' ? '#DC2626' : '#F59E0B',
    popup: <div className="map-report-popup"><b>Report #{report.id} · {report.title}</b><span>{report.category?.replaceAll('_', ' ')} · {report.status?.replaceAll('_', ' ')}</span><button type="button" onClick={() => onOpenReport?.(report)}>Open report and evidence</button></div>,
  }))
  const dateLabel = result?.after ? `${result.after.first_observation_date || result.after.start_date} to ${result.after.last_observation_date || result.after.end_date}` : recentS2 ? `${recentS2.first_observation_date || recentS2.start_date} to ${recentS2.last_observation_date || recentS2.end_date}` : 'Loading recent Sentinel-2 observations.'
  const selectedMeta = mapMode === 'sentinel1' ? radar : mapMode === 'natural' ? result : null
  const noTileMessage = mapMode === 'pipeline'
    ? ''
    : mapMode === 'evidence'
      ? 'Pins locate submitted reports with attached evidence. Aerial and drone imagery are not configured.'
      : mapMode === 'comparison' && !result
        ? 'Run Compare observations above to request real Sentinel-2 data for the selected date ranges.'
        : mapMode === 'ndvi' && !result
          ? 'Run Compare observations above to request real Sentinel-2 NDVI for the selected date ranges.'
          : ['natural', 'water'].includes(mapMode) && !result && s2Error
            ? `${s2Error} The street map and report pins remain available.`
            : ''

  const simpleMap = (mode = mapMode) => {
    const isWaste = mode === 'dumping'
    const isHeat = mode === 'heatmap'
    const isEvidence = mode === 'evidence'
    const isPipeline = mode === 'pipeline'
    const points = isEvidence ? reportLayer.filter((report) => report.image_path || report.evidence_items?.length)
      : isPipeline ? waterReports : isWaste ? wasteReports : mode === 'street' ? reportLayer : reportLayer
    const selectedHotspots = isHeat ? cells(locatedReports) : isWaste ? cells(wasteReports) : []
    const satellite = mode === 'natural' ? result?.after?.tile_url || recentS2?.tile_url
      : mode === 'ndvi' ? result?.after?.ndvi_tile_url : ''
    const waterIndex = mode === 'water' ? result?.after?.water_tile_url || recentS2?.water_tile_url : ''
    const radarUrl = mode === 'sentinel1' ? radar?.tile_url : ''
    return <MapView center={viewCenter} zoom={mapViewport.zoom} maxZoom={19} satelliteMaxZoom={14} onViewportChange={updateMapViewport}
      geoJsonLayers={mode === 'pipeline' ? verifiedInfrastructure.filter((layer) => enabledInfrastructure.includes(layer.id)).map((layer) => ({ id: layer.id, data: layer.geojson })) : []} satelliteTileUrl={satellite || ''} satelliteOpacity={opacity / 100}
      satelliteAttribution={mode === 'ndvi' ? 'NDVI visualization · Google Earth Engine / Copernicus Sentinel‑2' : mode === 'comparison' ? 'NDVI change · Google Earth Engine / Copernicus Sentinel‑2' : 'Satellite imagery · Google Earth Engine / Copernicus Sentinel‑2'}
      waterTileUrl={waterIndex || ''} waterOpacity={opacity / 100}
      radarTileUrl={radarUrl || ''} radarOpacity={opacity / 100}
      markers={markersFor(points)} hotspots={selectedHotspots} onReportClick={onOpenReport} onMapClick={onSelectLocation}
      selectedLocation={center} syncKey={mode === 'comparison' ? 'gee-before-after' : ''} height="min(58vh, 540px)"/>
  }

  return <section className="map-selection-panel">
    <div className="map-selection-heading"><div><span>INTELLIGENT MAP SELECTION</span><h3>Choose a map for your investigation</h3><p>Recommendations guide review; every map remains selectable. Layers are only shown when their real source is available.</p></div></div>
    <div className="map-selection-controls"><label>Detection focus<select value={detectionType} onChange={(event) => setDetectionType(event.target.value)}><option value="water_leakage">Water leakage</option><option value="illegal_waste">Illegal waste dump</option><option value="environmental_change">Environmental change</option></select></label><label>Selected map view<select value={mapMode} onChange={(event) => setMapMode(event.target.value)}>{MAPS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label><label className="map-opacity-control">Satellite layer opacity <span>{opacity}%</span><input type="range" min="0" max="100" value={opacity} onChange={(event) => setOpacity(Number(event.target.value))}/></label></div>
    <div className="map-recommendations"><b>Recommended for {detectionType === 'water_leakage' ? 'water leakage' : detectionType === 'illegal_waste' ? 'illegal waste review' : 'environmental change'}</b><div>{recommendations.map(([key, reason]) => <button key={key} className={mapMode === key ? 'is-selected' : ''} onClick={() => setMapMode(key)} title={reason}><span>{MAPS.find(([mode]) => mode === key)?.[1]}</span><small>{reason}</small></button>)}</div></div>
    {mapMode === 'pipeline' && <div className="map-source-notice utility-gis-manager">
      <div className="utility-gis-summary"><b>Utility GIS data</b>{verifiedInfrastructure.length ? <span>Utility network loaded successfully. {verifiedInfrastructure.length} active dataset(s).</span> : <span>No utility network is loaded. Import utility GeoJSON (WGS84).</span>}</div>
      <div className="utility-gis-import" onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); selectInfrastructureFile(event.dataTransfer.files?.[0]) }}>
        <strong>Import utility infrastructure</strong><small>Drop a .geojson or .json file here, or select one to preview it. The file must use longitude, latitude coordinates in EPSG:4326.</small>
        <label>Select GeoJSON file<input type="file" accept=".json,.geojson,application/geo+json,application/json" disabled={infrastructureBusy} onChange={(event) => { selectInfrastructureFile(event.target.files?.[0]); event.target.value = '' }}/></label>
      </div>
      {infrastructureDraft && <section className="utility-gis-preview">
        <h4>Review dataset before import</h4>
        <label>Dataset name<input value={infrastructureDraft.name} maxLength="120" onChange={(event) => { setInfrastructureDraft((draft) => ({ ...draft, name: event.target.value })); setInfrastructureValidation(null) }}/></label>
        <label className="utility-crs-confirm"><input type="checkbox" checked={crsConfirmed} onChange={(event) => { setCrsConfirmed(event.target.checked); setInfrastructureValidation(null) }}/> I confirm the source data is in EPSG:4326 (WGS84); its first coordinate is longitude and its second is latitude.</label>
        <div><b>File preview:</b> {infrastructureDraft.file.name} · {Array.isArray(infrastructureDraft.geojson.features) ? infrastructureDraft.geojson.features.length : 'feature count unavailable'} declared feature(s)</div>
        {Array.isArray(infrastructureDraft.geojson.features) && <ul>{infrastructureDraft.geojson.features.slice(0, 4).map((feature, index) => <li key={index}>Feature {index + 1}: {feature?.geometry?.type || 'missing geometry'} · {JSON.stringify(feature?.properties || {})}</li>)}</ul>}
        <div className="utility-gis-actions"><button type="button" disabled={infrastructureBusy || !crsConfirmed || infrastructureDraft.name.trim().length < 2} onClick={validateInfrastructure}>{infrastructureBusy ? 'Validating…' : 'Validate dataset'}</button><button type="button" disabled={infrastructureBusy || !infrastructureValidation} onClick={importInfrastructure}>{infrastructureBusy ? 'Importing…' : 'Import validated dataset'}</button><button type="button" disabled={infrastructureBusy} onClick={() => { setInfrastructureDraft(null); setInfrastructureValidation(null) }}>Cancel</button></div>
      </section>}
      {infrastructureNotice && <p role="status" className="utility-gis-success">{infrastructureNotice}</p>}{infrastructureError && <p role="alert" className="utility-gis-error">{infrastructureError}</p>}
      <div className="utility-gis-datasets"><b>Datasets</b>{infrastructure.map((layer) => <div className="utility-gis-dataset" key={layer.id}>
        <label><input type="checkbox" checked={Boolean(layer.active)} disabled={infrastructureBusy || (layer.crs !== 'EPSG:4326' && !layer.active)} onChange={() => toggleInfrastructure(layer)}/><span><strong>{layer.name}</strong><small>{layer.feature_count ?? layer.geojson?.features?.length ?? 0} features · {layer.crs || 'CRS unverified'} · {layer.source}</small></span></label>
        {layer.crs !== 'EPSG:4326' && <small className="utility-gis-warning">CRS not confirmed. Re-import after verifying/reprojecting this legacy dataset before it can be displayed.</small>}
        {layer.active && layer.crs === 'EPSG:4326' && <button type="button" onClick={() => deactivateInfrastructure(layer)} disabled={infrastructureBusy}>Deactivate dataset</button>}
      </div>)}{!infrastructure.length && <small>No utility datasets have been imported.</small>}</div>
      {verifiedInfrastructure.length > 0 && <div className="utility-gis-legend"><b>Map legend</b><span><i className="pipe"/> Pipelines</span><span><i className="valve"/> Valves</span><span><i className="junction"/> Junctions</span><span><i className="connection"/> Water connections</span><span><i className="pump"/> Pumping stations</span></div>}
      <small>Imported infrastructure is real source data. Approximate proximity provides location context only; it is not evidence that a leak occurred.</small>
    </div>}
    <div className="map-current-heading"><div><b>{MAPS.find(([key]) => key === mapMode)?.[1]}</b><small>{['natural', 'water'].includes(mapMode) && (result?.after || recentS2) ? `${result?.dataset || recentS2.layer} · ${dateLabel} · ${result?.after?.scene_count || recentS2.scene_count} scenes` : mapMode === 'ndvi' && result?.after ? `${result.dataset} · ${dateLabel} · ${result.after.scene_count} scenes` : mapMode === 'sentinel1' && radar?.available ? `${radar.dataset} VV · ${radar.first_observation_date || radar.start_date} to ${radar.last_observation_date || radar.end_date} · ${radar.scene_count} scenes` : MAPS.find(([key]) => key === mapMode)?.[2]}</small><small>Click the map to select a suspected location and refresh the coordinates above.</small></div>{['natural', 'water'].includes(mapMode) && s2Loading && !result && <span className="map-loading" role="status">Loading Sentinel-2 observations.</span>}{mapMode === 'sentinel1' && radarLoading && <span className="map-loading" role="status">Loading Sentinel-1 observations.</span>}</div>
    {mapMode === 'comparison' && result?.available ? <div className="geo-map-grid map-sync-grid">
      <SatelliteMap title="Before · Sentinel‑2 natural color" period={result.before} center={viewCenter} selectedLocation={center} zoom={mapViewport.zoom} layer={result.before.tile_url} opacity={opacity / 100} onMapClick={onSelectLocation} onViewportChange={updateMapViewport}/>
      <SatelliteMap title="After · Sentinel‑2 natural color" period={result.after} center={viewCenter} selectedLocation={center} zoom={mapViewport.zoom} layer={result.after.tile_url} opacity={opacity / 100} onMapClick={onSelectLocation} onViewportChange={updateMapViewport}/>
      <SatelliteMap title="NDVI change · after minus before" period={result.after} center={viewCenter} selectedLocation={center} zoom={mapViewport.zoom} layer={result.ndvi_change.tile_url} opacity={opacity / 100} onMapClick={onSelectLocation} onViewportChange={updateMapViewport} change/>
    </div> : simpleMap()}
    {mapMode === 'comparison' && result?.available && <div className="map-legends"><Legend title="NDVI change (after − before)" items={['−0.35 · lower', '0 · no change', '+0.35 · higher']} colors={['#B91C1C', '#F8FAFC', '#15803D']}/></div>}
    {mapMode === 'ndvi' && result?.available && <div className="map-legends"><Legend title="After-period NDVI" items={['−0.2 · low/negative', '0.3 · mixed', '0.8 · higher vegetation response']} colors={['#B91C1C', '#F8FAFC', '#15803D']}/></div>}
    {mapMode === 'water' && !result && recentS2?.available && <div className="map-legends"><Legend title="Possible surface water ? MNDWI &gt; 0" items={['Possible water-like pixels; not a leak confirmation']} colors={['#20D9FF']}/></div>}
    {mapMode === 'water' && result?.available && <div className="map-legends"><Legend title="MNDWI (after period)" items={['−0.5 · lower water-like response', '0', '+0.5 · higher water-like response']} colors={['#8C510A', '#F7F7F7', '#01665E']}/></div>}
    {mapMode === 'sentinel1' && radar?.available && <div className="map-legends"><Legend title="Sentinel‑1 VV backscatter (dB)" items={['−25 dB', '−12 dB', '0 dB']} colors={['#111827', '#64748B', '#F8FAFC']}/></div>}
    {['dumping', 'heatmap'].includes(mapMode) && <div className="map-report-summary">Showing {mapMode === 'dumping' ? wasteReports.length : locatedReports.length} real geolocated {mapMode === 'dumping' ? 'waste/garbage reports' : 'incident reports'}. Clusters summarize submitted cases and do not establish illegal dumping or environmental risk.</div>}
    {mapMode === 'evidence' && <div className="map-report-summary">Showing {reportLayer.filter((report) => report.image_path || report.evidence_items?.length).length} report locations with attached uploaded evidence. Open a marker to review the original files.</div>}
    {detectionType === 'illegal_waste' && <div className="map-source-notice">Roads and mapped waterways are visible on the standard OpenStreetMap base where community map data exists. No dedicated protected-area layer or high-resolution aerial/drone imagery source is configured.</div>}
    {noTileMessage && <div className="map-source-notice" role="status">{noTileMessage}</div>}
    {mapMode === 'sentinel1' && radarError && <div className="map-source-notice" role="status">{radarError} The street map and report pins remain available.</div>}
    {detectionType === 'water_leakage' && <div className="map-critical-warning"><b>Water-leak limitation</b><span>Satellite imagery cannot reliably confirm an underground pipe leak. Verification requires field inspection, utility infrastructure records, acoustic or pressure testing, and supporting evidence.</span></div>}
    {selectedMeta?.available && mapMode === 'sentinel1' && <p className="map-layer-limit">{radar.interpretation_limit}</p>}
    {mapMode === 'comparison' && result?.available && <p className="map-layer-limit">{result.interpretation_limit} Natural-color, NDVI and water-index composites use the date windows above; exact observation coverage is shown per map.</p>}
  </section>
}

function SatelliteMap({ title, period, center, selectedLocation, zoom = 13, layer, opacity, onMapClick, onViewportChange, change = false }) {
  return <section className="geo-map-card"><header><div><b>{title}</b><small>{period.first_observation_date || period.start_date} – {period.last_observation_date || period.end_date} · {period.scene_count} scenes</small></div>{change && <span>− decrease · + increase</span>}</header><MapView center={center} zoom={zoom} maxZoom={19} satelliteMaxZoom={14} satelliteTileUrl={layer} satelliteOpacity={opacity} satelliteAttribution="Satellite imagery · Google Earth Engine / Copernicus Sentinel‑2" selectedLocation={selectedLocation} onMapClick={onMapClick} onViewportChange={onViewportChange} syncKey="gee-before-after" height="290px"/></section>
}

function Legend({ title, items, colors }) {
  return <div className="map-legend"><b>{title}</b><div>{items.map((item, index) => <span key={item}><i style={{ background: colors[index] }}/>{item}</span>)}</div></div>
}

function makeCells(items) {
  const cells = new Map()
  items.forEach((report) => {
    const lat = Number(report.latitude), lon = Number(report.longitude)
    const key = `${Math.floor(lat / .01)}:${Math.floor(lon / .01)}`
    if (!cells.has(key)) cells.set(key, { latitudes: [], longitudes: [], reports: [] })
    const cell = cells.get(key); cell.latitudes.push(lat); cell.longitudes.push(lon); cell.reports.push(report)
  })
  return [...cells.values()].map((cell, index) => ({
    id: index, latitude: cell.latitudes.reduce((a, b) => a + b, 0) / cell.latitudes.length,
    longitude: cell.longitudes.reduce((a, b) => a + b, 0) / cell.longitudes.length,
    count: cell.reports.length, dominant_category: cell.reports[0]?.category || 'other',
    radius: Math.min(38, 9 + cell.reports.length * 3), fillColor: cell.reports.length > 5 ? '#DC2626' : '#F59E0B',
    reports: cell.reports,
  }))
}
