import { useEffect, useRef } from 'react'
import * as L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import type { SiteStatus } from '../../api/sites'

const riskLabels = {
  normal: 'Normal',
  watch: 'Vigilance',
  warning: 'Alerte',
  critical: 'Critique',
} as const

interface SitesMapProps {
  sites: SiteStatus[]
  onSiteSelect: (siteId: number) => void
}

function SitesMap({ sites, onSiteSelect }: SitesMapProps) {
  const mapElement = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const element = mapElement.current
    if (!element || sites.length === 0) {
      return
    }

    const map = L.map(element, {
      scrollWheelZoom: false,
    })
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map)

    const markers = L.featureGroup()
    sites.forEach((site) => {
      const riskLevel = site.risk_level ?? 'unknown'
      const marker = L.marker([site.lat, site.lon], {
        icon: L.divIcon({
          className: 'pluvia-marker-icon',
          html: `<span class="pluvia-marker pluvia-marker-${riskLevel}"></span>`,
          iconSize: [24, 24],
          iconAnchor: [12, 12],
        }),
        title: site.name,
        alt: `${site.name} — ${site.risk_level ? riskLabels[site.risk_level] : 'Indisponible'}`,
      })

      const popup = document.createElement('div')
      popup.className = 'map-popup'
      const name = document.createElement('strong')
      name.textContent = site.name
      const risk = document.createElement('span')
      risk.textContent = site.risk_level
        ? riskLabels[site.risk_level]
        : 'Risque indisponible'
      const waterLevel = document.createElement('span')
      waterLevel.textContent = site.water_level_cm === null
        ? 'Niveau d’eau indisponible'
        : `Niveau d’eau : ${site.water_level_cm} cm`
      popup.append(name, risk, waterLevel)

      marker.bindPopup(popup)
      marker.on('click', () => onSiteSelect(site.site_id))
      markers.addLayer(marker)
    })

    markers.addTo(map)
    map.fitBounds(markers.getBounds(), {
      padding: [32, 32],
      maxZoom: 12,
    })

    return () => {
      map.remove()
    }
  }, [onSiteSelect, sites])

  return <div className="sites-map" ref={mapElement} aria-label="Carte des sites surveillés" />
}

export default SitesMap
