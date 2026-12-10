import { useEffect, useRef, useState } from 'react'
import { Map as MapLibreMap, Marker, Popup, NavigationControl } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import type { SiteStatus } from '../../api/sites'

const riskLabels = {
  normal: 'Normal',
  watch: 'Watch',
  warning: 'Warning',
  critical: 'Critical',
} as const

const riskColors: Record<string, string> = {
  normal: '#22c55e',
  watch: '#eab308',
  warning: '#f97316',
  critical: '#ef4444',
  unknown: '#64748b',
}

interface SitesMapProps {
  sites: SiteStatus[]
  onSiteSelect: (siteId: number) => void
}

function SitesMap({ sites, onSiteSelect }: SitesMapProps) {
  const mapElement = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const markersRef = useRef<Marker[]>([])
  const [is3D, setIs3D] = useState(true)
  const [orbit, setOrbit] = useState(false)

  useEffect(() => {
    const element = mapElement.current
    if (!element || mapRef.current) {
      return
    }

    try {
      const map = new MapLibreMap({
        container: element,
        style: {
          version: 8,
          sources: {
            osm: {
              type: 'raster',
              tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
              tileSize: 256,
              attribution: '&copy; OpenStreetMap contributors',
            },
          },
          layers: [
            {
              id: 'osm-tiles',
              type: 'raster',
              source: 'osm',
              minzoom: 0,
              maxzoom: 19,
            },
          ],
        },
        center: [10.17, 36.815],
        zoom: 12.2,
        pitch: 55,
        bearing: -20,
      })
      map.addControl(new NavigationControl(), 'bottom-right')
      mapRef.current = map

      return () => {
        markersRef.current.forEach((m) => m.remove())
        markersRef.current = []
        map.remove()
        mapRef.current = null
      }
    } catch (err) {
      console.error('MapLibre init error:', err)
    }
  }, [])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    map.easeTo({
      pitch: is3D ? 55 : 0,
      bearing: is3D ? -20 : 0,
      duration: 600,
    })
  }, [is3D])

  useEffect(() => {
    if (!orbit) return
    const timer = window.setInterval(() => {
      const map = mapRef.current
      if (map) {
        map.rotateTo((map.getBearing() + 0.6) % 360, { duration: 0 })
      }
    }, 50)
    return () => window.clearInterval(timer)
  }, [orbit])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    markersRef.current.forEach((m) => m.remove())
    markersRef.current = []

    sites.forEach((site) => {
      const riskLevel = site.risk_level ?? 'unknown'
      const color = riskColors[riskLevel] ?? riskColors.unknown
      const riskLabel = site.risk_level
        ? riskLabels[site.risk_level]
        : 'Unknown'
      const waterLevel = site.water_level_cm === null
        ? 'Unavailable'
        : `${site.water_level_cm.toFixed(1)} cm`

      const el = document.createElement('button')
      el.type = 'button'
      el.ariaLabel = `${site.name} (${riskLabel})`
      el.style.width = '20px'
      el.style.height = '20px'
      el.style.borderRadius = '50%'
      el.style.border = '3px solid #ffffff'
      el.style.background = color
      el.style.boxShadow = `0 0 12px ${color}`
      el.style.cursor = 'pointer'
      el.addEventListener('click', () => onSiteSelect(site.site_id))

      const popup = new Popup({ offset: 18 }).setHTML(
        `<div style="font-family:system-ui,sans-serif;font-size:12px;color:#0f172a;">
          <strong>${site.name}</strong><br/>
          Level: <b>${waterLevel}</b><br/>
          Risk: <b style="color:${color}">${riskLabel}</b>
        </div>`
      )

      const marker = new Marker({ element: el })
        .setLngLat([site.lon, site.lat])
        .setPopup(popup)
        .addTo(map)
      markersRef.current.push(marker)
    })
  }, [onSiteSelect, sites])

  return (
    <div style={{ position: 'relative', width: '100%' }}>
      <div
        style={{
          position: 'absolute',
          top: '12px',
          left: '12px',
          zIndex: 10,
          display: 'flex',
          gap: '8px',
        }}
      >
        <button
          type="button"
          onClick={() => setIs3D((v) => !v)}
          style={{
            padding: '6px 12px',
            borderRadius: '8px',
            border: '1px solid #cbd5e1',
            background: is3D ? '#0f172a' : '#ffffff',
            color: is3D ? '#ffffff' : '#0f172a',
            fontWeight: 600,
            fontSize: '12px',
            cursor: 'pointer',
            boxShadow: '0 2px 6px rgba(0,0,0,0.15)',
          }}
        >
          {is3D ? '3D Active' : '2D'}
        </button>
        <button
          type="button"
          onClick={() => setOrbit((v) => !v)}
          style={{
            padding: '6px 12px',
            borderRadius: '8px',
            border: '1px solid #cbd5e1',
            background: orbit ? '#2563eb' : '#ffffff',
            color: orbit ? '#ffffff' : '#0f172a',
            fontWeight: 600,
            fontSize: '12px',
            cursor: 'pointer',
            boxShadow: '0 2px 6px rgba(0,0,0,0.15)',
          }}
        >
          {orbit ? 'Orbit ON' : 'Orbit'}
        </button>
      </div>
      <div
        className="sites-map"
        ref={mapElement}
        role="region"
        aria-label="Carte 3D des sites surveillés dans le Grand Tunis"
        style={{ width: '100%', height: '420px', borderRadius: '12px' }}
      />
    </div>
  )
}

export default SitesMap
