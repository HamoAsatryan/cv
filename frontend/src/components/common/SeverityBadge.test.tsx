import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { SeverityBadge } from "./SeverityBadge";
import { toneForStatus } from "./StatusBadge";

describe("SeverityBadge", () => {
  it("renders a label for each severity", () => {
    render(<SeverityBadge severity="critical" />);
    expect(screen.getByText("Critical")).toBeInTheDocument();
  });

  it("renders 'None' when severity is null", () => {
    render(<SeverityBadge severity={null} />);
    expect(screen.getByText("None")).toBeInTheDocument();
  });
});

describe("toneForStatus", () => {
  it("maps healthy states to success", () => {
    expect(toneForStatus("running")).toBe("success");
    expect(toneForStatus("healthy")).toBe("success");
  });
  it("maps failure states to destructive", () => {
    expect(toneForStatus("error")).toBe("destructive");
    expect(toneForStatus("unhealthy")).toBe("destructive");
  });
  it("maps disabled to muted", () => {
    expect(toneForStatus("disabled")).toBe("muted");
  });
});
