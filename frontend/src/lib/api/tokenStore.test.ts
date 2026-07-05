import { describe, expect, it, beforeEach } from "vitest";
import { decodeAccessToken, tokenStore } from "./tokenStore";

function makeJwt(payload: Record<string, unknown>): string {
  const b64 = (obj: object) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return `${b64({ alg: "HS256", typ: "JWT" })}.${b64(payload)}.signature`;
}

describe("decodeAccessToken", () => {
  it("decodes the payload claims", () => {
    const token = makeJwt({ sub: "u1", email: "a@b.com", is_super_admin: true, exp: 1, iat: 0 });
    const claims = decodeAccessToken(token);
    expect(claims?.sub).toBe("u1");
    expect(claims?.is_super_admin).toBe(true);
  });
  it("returns null for malformed tokens", () => {
    expect(decodeAccessToken("not-a-jwt")).toBeNull();
  });
});

describe("tokenStore", () => {
  beforeEach(() => localStorage.clear());

  it("saves and reads a token pair", () => {
    tokenStore.save({ accessToken: "a", refreshToken: "r", expiresIn: 900 });
    expect(tokenStore.getAccess()).toBe("a");
    expect(tokenStore.getRefresh()).toBe("r");
    expect(tokenStore.getExpiry()).toBeGreaterThan(Date.now());
  });

  it("reports valid access before expiry and clears tokens", () => {
    tokenStore.save({ accessToken: "a", refreshToken: "r", expiresIn: 900 });
    expect(tokenStore.hasValidAccess()).toBe(true);
    tokenStore.clear();
    expect(tokenStore.getAccess()).toBeNull();
    expect(tokenStore.hasValidAccess()).toBe(false);
  });

  it("treats an expired token as invalid", () => {
    tokenStore.save({ accessToken: "a", refreshToken: "r", expiresIn: -1 });
    expect(tokenStore.hasValidAccess()).toBe(false);
  });
});
