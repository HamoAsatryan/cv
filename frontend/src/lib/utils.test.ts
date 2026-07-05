import { describe, expect, it } from "vitest";
import { cn, formatDuration, formatNumber, formatPercent, truncate } from "./utils";

describe("cn", () => {
  it("merges and dedupes tailwind classes", () => {
    const hidden = false as boolean;
    expect(cn("p-2", "p-4")).toBe("p-4");
    expect(cn("text-sm", hidden && "hidden", "font-bold")).toBe("text-sm font-bold");
  });
});

describe("formatPercent", () => {
  it("formats a fractional rate", () => {
    expect(formatPercent(0.1234)).toBe("12.3%");
    expect(formatPercent(0.1234, 0)).toBe("12%");
  });
  it("handles nullish", () => {
    expect(formatPercent(null)).toBe("—");
    expect(formatPercent(undefined)).toBe("—");
  });
});

describe("formatNumber", () => {
  it("adds separators", () => {
    expect(formatNumber(1234567)).toBe((1234567).toLocaleString());
  });
  it("handles nullish", () => {
    expect(formatNumber(null)).toBe("—");
  });
});

describe("formatDuration", () => {
  it("formats seconds, minutes, hours and days", () => {
    expect(formatDuration(45)).toBe("45s");
    expect(formatDuration(90)).toBe("1m 30s");
    expect(formatDuration(3600)).toBe("1h");
    expect(formatDuration(90000)).toBe("1d 1h");
  });
  it("handles nullish", () => {
    expect(formatDuration(undefined)).toBe("—");
  });
});

describe("truncate", () => {
  it("truncates long strings", () => {
    expect(truncate("hello world", 5)).toBe("hello…");
    expect(truncate("short", 10)).toBe("short");
  });
});
