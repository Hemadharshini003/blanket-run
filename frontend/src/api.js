// Single API helper for Blanket Run: retries once on network errors and surfaces API messages.

const RAW_BASE_URL = import.meta.env.VITE_API_URL || "";
const BASE_URL = RAW_BASE_URL.replace(/\/+$/, "");

async function fetchWithSingleRetry(url, options) {
  try {
    return await fetch(url, options);
  } catch (err) {
    // Only retry network failures (fetch rejections); HTTP 4xx/5xx resolve normally.
    try {
      return await fetch(url, options);
    } catch {
      throw new Error("You seem to be offline");
    }
  }
}

export async function apiRequest(path, { method = "GET", body } = {}) {
  if (!BASE_URL) {
    throw new Error("VITE_API_URL is missing. Copy .env.example to .env and rebuild.");
  }

  const headers = {};
  const options = { method, headers };

  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  const response = await fetchWithSingleRetry(`${BASE_URL}${path}`, options);

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const msg = (data && data.message) || `Request failed (${response.status})`;
    throw new Error(msg);
  }

  return data;
}

export const getBundles = () => apiRequest("/bundles");

export const createBundle = (payload) =>
  apiRequest("/bundles", { method: "POST", body: payload });

export const getRequests = (demoTemp = "") => {
  const qs =
    demoTemp !== "" && demoTemp !== null && demoTemp !== undefined
      ? `?demoTemp=${encodeURIComponent(demoTemp)}`
      : "";
  return apiRequest(`/requests${qs}`);
};

export const getTrip = (lat, lng, demoTemp = "") => {
  const params = new URLSearchParams({
    lat: String(lat),
    lng: String(lng),
  });
  if (demoTemp !== "" && demoTemp !== null && demoTemp !== undefined) {
    params.set("demoTemp", String(demoTemp));
  }
  return apiRequest(`/trip?${params.toString()}`);
};

export const createRequest = (payload) =>
  apiRequest("/requests", { method: "POST", body: payload });

export const updateRequestNeed = (requestId, needed) =>
  apiRequest(`/requests/${encodeURIComponent(requestId)}`, {
    method: "PATCH",
    body: { needed },
  });

export const getShelters = (status) => {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest(`/shelters${qs}`);
};

export const createShelter = (payload) =>
  apiRequest("/shelters", { method: "POST", body: payload });

export const approveShelter = (shelterId) =>
  apiRequest(`/shelters/${encodeURIComponent(shelterId)}/approve`, {
    method: "POST",
  });

export const rejectShelter = (shelterId) =>
  apiRequest(`/shelters/${encodeURIComponent(shelterId)}/reject`, {
    method: "POST",
  });

export const getOrganiserSummary = () => apiRequest("/organiser/summary");

export const createClaim = (payload) =>
  apiRequest("/claims", { method: "POST", body: payload });

export const pickupClaim = (claimId, { qrToken, real_qty } = {}) =>
  apiRequest(`/claims/${encodeURIComponent(claimId)}/pickup`, {
    method: "POST",
    body: { qrToken, ...(real_qty !== undefined ? { real_qty } : {}) },
  });

export const deliverClaim = (claimId, { qrToken, received_qty } = {}) =>
  apiRequest(`/claims/${encodeURIComponent(claimId)}/deliver`, {
    method: "POST",
    body: { qrToken, ...(received_qty !== undefined ? { received_qty } : {}) },
  });

export const releaseClaim = (claimId) =>
  apiRequest(`/claims/${encodeURIComponent(claimId)}/release`, { method: "POST" });

export const getVolunteerClaims = (volunteerName) =>
  apiRequest(`/claims?volunteer=${encodeURIComponent(volunteerName)}`);

export const getBundleClaims = (bundleId) =>
  apiRequest(`/claims?bundleId=${encodeURIComponent(bundleId)}`);

export const getRequestClaims = (requestId) =>
  apiRequest(`/claims?requestId=${encodeURIComponent(requestId)}`);

export const getClaimQr = (claimId, volunteerName) =>
  apiRequest(
    `/claims/${encodeURIComponent(claimId)}/qr?volunteer=${encodeURIComponent(volunteerName)}`
  );

export const getNearbyPoints = (lat, lng) =>
  apiRequest(`/points/nearby?lat=${encodeURIComponent(lat)}&lng=${encodeURIComponent(lng)}`);

export const pledgeDonation = (payload) =>
  apiRequest("/donations", { method: "POST", body: payload });

export const getDonations = ({ donorId, collectionPoint, pointId } = {}) => {
  const params = new URLSearchParams();
  if (donorId) params.set("donorId", donorId);
  if (collectionPoint) params.set("collectionPoint", collectionPoint);
  if (pointId) params.set("pointId", pointId);
  return apiRequest(`/donations?${params.toString()}`);
};

export const confirmDonation = (donationId, received_qty) =>
  apiRequest(`/donations/${encodeURIComponent(donationId)}/confirm`, {
    method: "POST",
    body: received_qty !== undefined ? { received_qty } : {},
  });

export const cancelDonation = (donationId) =>
  apiRequest(`/donations/${encodeURIComponent(donationId)}/cancel`, { method: "POST" });
