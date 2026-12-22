import { MapContainer, TileLayer, Marker, Popup, CircleMarker, GeoJSON, useMap, useMapEvents } from 'react-leaflet'
import { useEffect, useRef } from 'react'
import L from 'leaflet'

const defaultIcon = L.icon({
  iconUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png',
  iconRetinaUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png',
  shadowUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png',
  iconSize: [25, 41],
  iconAnchor: [12, 41],
})
L.Marker.prototype.options.icon = defaultIcon

const synchronizedMaps = new Map()

function utilityCategory(properties = {}, geometryType = '') {
  const text = ['asset_type', 'feature_type', 'utility_type', 'type', 'category', 'asset', 'name']
    .map((key) => String(properties[key] || '')).join(' ').toLowerCase().replaceAll('_', ' ')
  if (text.includes('valve') || text.includes('hydrant')) return 'valve'
  if (['junction', 'joint', 'node', 'tee'].some((word) => text.includes(word))) return 'junction'
  if (['connection', 'service', 'distribution point', 'water point'].some((word) => text.includes(word))) return 'water_connection'
  if (text.includes('pump') || text.includes('station')) return 'pumping_station'
  if (['LineString', 'MultiLineString'].includes(geometryType) || ['pipe', 'main', 'pipeline', 'route'].some((word) => text.includes(word))) return 'pipeline'
  return 'utility_asset'
}

const utilityColors = { pipeline: '#2563EB', valve: '#F97316', junction: '#9333EA', water_connection: '#06B6D4', pumping_station: '#16A34A', utility_asset: '#475569' }

export default function MapView({
  center = [19.076, 72.8777],
  zoom = 13,
  maxZoom = 19,
  satelliteMaxZoom = 14,
  markers = [],
  hotspots = [],
  geoJsonLayers = [],
  satelliteTileUrl = '',
  satelliteAttribution = 'Satellite imagery &copy; Google Earth Engine / Copernicus Sentinel-2',
  satelliteOpacity = 1,
  waterTileUrl = '',
  waterOpacity = 0.85,
  radarTileUrl = '',
  radarOpacity = 1,
  syncKey = '',
  selectedLocation = null,
  onHotspotClick,
  onReportClick,
  onMapClick,
  onViewportChange,
  height = '400px',
}) {
  return (
    <div className="map-container" style={{ height }}>
      <MapContainer center={center} zoom={zoom} maxZoom={maxZoom} style={{ height: '100%', width: '100%' }}>
        <MapCenterUpdater center={center} zoom={zoom} maxZoom={maxZoom} />
        <MapResizeObserver />
        <MapViewportReporter onViewportChange={onViewportChange} />
        <MapSynchronizer syncKey={syncKey} />
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          maxZoom={maxZoom}
        />
        {satelliteTileUrl && (
          <TileLayer
            attribution={satelliteAttribution}
            url={satelliteTileUrl}
            opacity={satelliteOpacity}
            maxNativeZoom={satelliteMaxZoom}
            maxZoom={maxZoom}
          />
        )}
        {waterTileUrl && (
          <TileLayer
            attribution='Surface water estimate &copy; Google Earth Engine / Copernicus Sentinel-2'
            url={waterTileUrl}
            opacity={waterOpacity}
            maxNativeZoom={13}
            maxZoom={maxZoom}
          />
        )}
        {geoJsonLayers.map((layer) => <GeoJSON key={layer.id} data={layer.data} style={(feature) => ({ color: utilityColors[utilityCategory(feature.properties, feature.geometry?.type)], weight: 4 })} pointToLayer={(feature, latlng) => { const color = utilityColors[utilityCategory(feature.properties, feature.geometry?.type)]; return L.circleMarker(latlng, { radius: 7, color, fillColor: color, fillOpacity: 0.9 }) }} onEachFeature={(feature, leafletLayer) => {
          const panel = document.createElement('div')
          const title = document.createElement('strong')
          title.textContent = feature.properties?.asset_type || feature.properties?.type || 'Imported utility feature'
          const details = document.createElement('pre')
          details.textContent = JSON.stringify(feature.properties || {}, null, 2)
          details.style.maxWidth = '260px'
          details.style.maxHeight = '180px'
          details.style.overflow = 'auto'
          panel.append(title, details)
          const zoomButton = document.createElement('button')
          zoomButton.type = 'button'
          zoomButton.textContent = 'Zoom to feature'
          zoomButton.addEventListener('click', (event) => {
            event.stopPropagation()
            if (typeof leafletLayer.getBounds === 'function' && leafletLayer._map) {
              leafletLayer._map.fitBounds(leafletLayer.getBounds(), { maxZoom: Math.min(18, maxZoom), padding: [24, 24] })
            }
          })
          panel.append(zoomButton)
          leafletLayer.bindPopup(panel)
        }} />)}
        {radarTileUrl && <TileLayer attribution='Radar backscatter &copy; Google Earth Engine / Copernicus Sentinel-1' url={radarTileUrl} opacity={radarOpacity} maxNativeZoom={14} maxZoom={maxZoom} />}
        {selectedLocation && <Marker position={selectedLocation}><Popup>Selected location</Popup></Marker>}
        {markers.map((m) => m.statusColor ? (
          <CircleMarker
            key={m.id || `${m.lat}-${m.lng}`}
            center={[m.lat, m.lng]}
            radius={8}
            pathOptions={{ color: 'var(--color-background)', weight: 2, fillColor: m.statusColor, fillOpacity: 0.95 }}
          >
            {m.popup && <Popup>{m.popup}</Popup>}
          </CircleMarker>
        ) : (
          <Marker
            key={m.id || `${m.lat}-${m.lng}`}
            position={[m.lat, m.lng]}
            draggable={Boolean(m.draggable)}
            eventHandlers={(m.onDrag || m.onClick) ? {
              click() { m.onClick?.() },
              dragend(event) {
                const point = event.target.getLatLng()
                m.onDrag(point.lat, point.lng)
              },
            } : undefined}
          >
            {m.popup && <Popup>{m.popup}</Popup>}
          </Marker>
        ))}
        {hotspots.map((h, i) => (
          <CircleMarker
            key={`hotspot-${i}`}
            center={[h.latitude, h.longitude]}
            radius={h.radius || Math.min(h.count * 5, 30)}
            eventHandlers={onHotspotClick ? { click: () => onHotspotClick(h) } : undefined}
            pathOptions={{ color: h.fillColor || 'var(--color-error)', fillColor: h.fillColor || 'var(--color-error)', fillOpacity: h.fillOpacity || 0.4, weight: 2 }}
          >
            <Popup>
              <strong>Report concentration</strong><br />
              {h.count} reports - {h.dominant_category?.replace(/_/g, ' ')}
              {h.high_priority_count > 0 && <><br/>{h.high_priority_count} high priority</>}
              {h.reports?.length > 0 && <div className="map-hotspot-reports">{h.reports.slice(0, 6).map((report) => <button key={report.id} type="button" onClick={(event) => { event.stopPropagation(); onReportClick?.(report) }}>#{report.id} - {report.title}</button>)}</div>}
            </Popup>
          </CircleMarker>
        ))}
        {onMapClick && <MapClickHandler onClick={onMapClick} />}
      </MapContainer>
    </div>
  )
}

function MapResizeObserver() {
  const map = useMap()

  useEffect(() => {
    const container = map.getContainer()
    const observedElement = container.parentElement || container
    let frameId = 0
    const refreshSize = () => {
      window.cancelAnimationFrame(frameId)
      frameId = window.requestAnimationFrame(() => map.invalidateSize({ animate: false, pan: false }))
    }
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(refreshSize)
    observer?.observe(observedElement)
    window.addEventListener('resize', refreshSize)
    refreshSize()

    return () => {
      observer?.disconnect()
      window.removeEventListener('resize', refreshSize)
      window.cancelAnimationFrame(frameId)
    }
  }, [map])

  return null
}

function MapCenterUpdater({ center, zoom, maxZoom }) {
  const map = useMap()
  const previousView = useRef({ center: [...center], zoom, maxZoom })
  useEffect(() => {
    map.setMaxZoom(maxZoom)
    const previous = previousView.current
    const centerChanged = previous.center[0] !== center[0] || previous.center[1] !== center[1]
    const zoomChanged = previous.zoom !== zoom
    if (centerChanged || zoomChanged || previous.maxZoom !== maxZoom) {
      const nextZoom = zoomChanged ? Math.min(zoom, maxZoom) : Math.min(map.getZoom(), maxZoom)
      const current = map.getCenter()
      const sameCenter = Math.abs(current.lat - center[0]) < 1e-7 && Math.abs(current.lng - center[1]) < 1e-7
      if (!sameCenter || map.getZoom() !== nextZoom) map.setView(center, nextZoom, { animate: false })
    }
    previousView.current = { center: [...center], zoom, maxZoom }
  }, [map, center[0], center[1], zoom, maxZoom])
  return null
}

function MapViewportReporter({ onViewportChange }) {
  const map = useMap()
  const callback = useRef(onViewportChange)
  callback.current = onViewportChange
  useEffect(() => {
    const report = () => {
      if (!callback.current) return
      const center = map.getCenter()
      callback.current({ center: [center.lat, center.lng], zoom: map.getZoom() })
    }
    map.on('moveend zoomend', report)
    return () => map.off('moveend zoomend', report)
  }, [map])
  return null
}

function MapClickHandler({ onClick }) {
  useMapEvents({
    click(e) {
      onClick(e.latlng.lat, e.latlng.lng)
    },
  })
  return null
}

function MapSynchronizer({ syncKey }) {
  const map = useMap()
  useEffect(() => {
    if (!syncKey) return undefined
    if (!synchronizedMaps.has(syncKey)) synchronizedMaps.set(syncKey, new Set())
    const group = synchronizedMaps.get(syncKey)
    group.add(map)
    const sync = () => {
      if (map.__synchronizing) return
      const center = map.getCenter()
      const zoom = map.getZoom()
      group.forEach((other) => {
        if (other === map) return
        const position = other.getCenter()
        if (Math.abs(position.lat - center.lat) < 1e-7 && Math.abs(position.lng - center.lng) < 1e-7 && other.getZoom() === zoom) return
        other.__synchronizing = true
        other.setView(center, zoom, { animate: false })
        other.__synchronizing = false
      })
    }
    map.on('moveend zoomend', sync)
    return () => {
      map.off('moveend zoomend', sync)
      group.delete(map)
      if (!group.size) synchronizedMaps.delete(syncKey)
    }
  }, [map, syncKey])
  return null
}
