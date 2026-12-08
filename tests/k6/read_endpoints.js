import http from "k6/http";
import { check } from "k6";

const BASE_URL = (__ENV.BASE_URL || "http://localhost:8000").replace(/\/+$/, "");
const SITE_ID = __ENV.SITE_ID || "1";
const VUS = Number(__ENV.VUS || "10");
const DURATION = __ENV.DURATION || "1m";

export const options = {
  scenarios: {
    read_endpoints: {
      executor: "constant-vus",
      vus: VUS,
      duration: DURATION,
      gracefulStop: "10s",
    },
  },
  thresholds: {
    http_req_duration: ["p(95)<500", "p(99)<1000"],
    http_req_failed: ["rate<0.01"],
    checks: ["rate>0.99"],
  },
};

function isJsonArray(response) {
  if (response.status !== 200) {
    return false;
  }
  try {
    return Array.isArray(response.json());
  } catch (_) {
    return false;
  }
}

export function setup() {
  if (__ENV.TOKEN) {
    return { token: __ENV.TOKEN };
  }

  if (!__ENV.TEST_USER_EMAIL || !__ENV.TEST_USER_PASSWORD) {
    throw new Error(
      "Set TOKEN or both TEST_USER_EMAIL and TEST_USER_PASSWORD; use an authority account."
    );
  }

  const response = http.post(
    `${BASE_URL}/auth/login`,
    JSON.stringify({
      email: __ENV.TEST_USER_EMAIL,
      password: __ENV.TEST_USER_PASSWORD,
    }),
    { headers: { "Content-Type": "application/json" }, tags: { name: "POST /auth/login (setup)" } }
  );
  const validLogin = check(response, {
    "setup login returns 200": (res) => res.status === 200,
  });
  if (!validLogin) {
    throw new Error(`Login failed with HTTP ${response.status}`);
  }

  const token = response.json("access_token");
  if (!token) {
    throw new Error("Login response did not contain access_token");
  }
  return { token };
}

export default function (data) {
  const headers = {
    Accept: "application/json",
    Authorization: `Bearer ${data.token}`,
  };

  const sites = http.get(`${BASE_URL}/sites`, {
    headers: { Accept: "application/json" },
    tags: { name: "GET /sites" },
  });
  check(sites, {
    "GET /sites returns a JSON array": isJsonArray,
  });

  const readings = http.get(`${BASE_URL}/sites/${SITE_ID}/readings?limit=20`, {
    headers,
    tags: { name: "GET /sites/{id}/readings" },
  });
  check(readings, {
    "GET site readings returns a JSON array": isJsonArray,
  });

  const health = http.get(`${BASE_URL}/sites/${SITE_ID}/health`, {
    headers,
    tags: { name: "GET /sites/{id}/health" },
  });
  check(health, {
    "GET site health returns online status": (response) => {
      if (response.status !== 200) {
        return false;
      }
      try {
        return typeof response.json("online") === "boolean";
      } catch (_) {
        return false;
      }
    },
  });

  const alerts = http.get(`${BASE_URL}/alerts?status=pending&limit=20`, {
    headers,
    tags: { name: "GET /alerts" },
  });
  check(alerts, {
    "GET alerts returns a JSON array": isJsonArray,
  });
}
