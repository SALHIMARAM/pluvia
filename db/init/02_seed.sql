INSERT INTO sites (name, lat, lon, site_type, vulnerability, mounting_height_cm, h_crit_cm) VALUES
 ('Lac 1 underpass',       36.8330, 10.2330, 'underpass',   0.9, 300, 150),
 ('Bardo low street',      36.8092, 10.1342, 'low street',  0.7, 250, 120),
 ('La Goulette drain',     36.8183, 10.3050, 'drain outlet',0.6, 280, 130),
 ('Ariana main crossing',  36.8665, 10.1647, 'low street',  0.8, 260, 125),
 ('Ben Arous underpass',   36.7531, 10.2189, 'underpass',   0.9, 320, 160),
 ('Manouba catch basin',   36.8081, 10.0972, 'drain outlet',0.5, 240, 110),
 ('La Marsa coastal road', 36.8782, 10.3247, 'low street',  0.6, 270, 120),
 ('Tunis center avenue',   36.8065, 10.1815, 'low street',  0.7, 260, 125);

INSERT INTO thresholds (site_id, watch_cm, warning_cm, critical_cm)
SELECT id, round((h_crit_cm*0.5)::numeric,1), round((h_crit_cm*0.75)::numeric,1), h_crit_cm FROM sites;

INSERT INTO devices (device_id, site_id)
SELECT 'node-' || lpad(id::text, 2, '0'), id FROM sites;

INSERT INTO message_templates (level, body) VALUES
 ('watch',    'Pluvia Sense: water is rising at {site}. Stay alert.'),
 ('warning',  'Pluvia Sense WARNING: flooding likely at {site}. Avoid the area.'),
 ('critical', 'Pluvia Sense CRITICAL: flooding at {site}. Do not enter. Move to higher ground.');

INSERT INTO users (email, password_hash, full_name, role) VALUES
 ('admin@pluvia.test',     crypt('Test1234!', gen_salt('bf')), 'Test Admin',     'admin'),
 ('authority@pluvia.test', crypt('Test1234!', gen_salt('bf')), 'Test Authority', 'authority'),
 ('citizen@pluvia.test',   crypt('Test1234!', gen_salt('bf')), 'Test Citizen',   'citizen');

INSERT INTO readings (time, device_id, site_id, water_distance_cm, water_level_cm, temp_c, battery_v, rain_digital, rain_analog, confidence)
SELECT now() - (g * interval '5 minutes'), 'node-01', 1, 300 - (20 + g), 20 + g, 22.0, 3.9, FALSE, 0, 1.0
FROM generate_series(0, 11) AS g;