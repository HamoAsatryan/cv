import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type {
  UploadedVideoResponse,
  VideoAnalysisReportResponse,
  VideoAnalysisStatusResponse,
} from "@/types/api";

vi.mock("@/features/projects/useActiveProject", () => ({
  useActiveProject: () => ({
    activeProjectId: "p1",
    activeProject: null,
    projects: [],
    isLoading: false,
    setActiveProjectId: () => {},
  }),
}));

const listVideos = vi.fn();
const getVideoStatus = vi.fn();
const getVideoReport = vi.fn();

vi.mock("@/features/videos/videosApi", () => ({
  listVideos: (...args: unknown[]) => listVideos(...args),
  getVideo: vi.fn(),
  getVideoStatus: (...args: unknown[]) => getVideoStatus(...args),
  getVideoReport: (...args: unknown[]) => getVideoReport(...args),
  startVideo: vi.fn(),
  cancelVideo: vi.fn(),
  restartVideo: vi.fn(),
  deleteVideo: vi.fn(),
  uploadVideo: vi.fn(),
}));

import { VideosPage } from "./VideosPage";

function video(overrides: Partial<UploadedVideoResponse>): UploadedVideoResponse {
  return {
    id: "v1",
    project_id: "p1",
    camera_id: "c1",
    job_id: "j1",
    original_filename: "clip.mp4",
    stored_filename: "v1.mp4",
    metadata: {
      duration_seconds: 12,
      fps: 25,
      width: 1920,
      height: 1080,
      frame_count: 300,
      resolution: "1920x1080",
    },
    status: "uploaded",
    progress: 0,
    frames_processed: 0,
    events_published: 0,
    event_source: "camera:c1",
    last_error: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    started_at: null,
    completed_at: null,
    ...overrides,
  };
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/videos"]}>
        <VideosPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("VideosPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  it("renders the drag-and-drop upload area and uploaded videos", async () => {
    listVideos.mockResolvedValue([
      video({ id: "v1", original_filename: "entrance.mp4", status: "completed", progress: 1 }),
      video({ id: "v2", original_filename: "aisle.mov", status: "processing", progress: 0.4 }),
    ]);

    renderPage();

    expect(screen.getByRole("button", { name: /upload video/i })).toBeInTheDocument();
    expect(await screen.findByText("entrance.mp4")).toBeInTheDocument();
    expect(screen.getByText("aisle.mov")).toBeInTheDocument();
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByText("Processing")).toBeInTheDocument();
  });

  it("shows the report and platform links for a completed video", async () => {
    listVideos.mockResolvedValue([
      video({ id: "v1", original_filename: "entrance.mp4", status: "completed", progress: 1, frames_processed: 300, events_published: 300 }),
    ]);
    const status: VideoAnalysisStatusResponse = {
      video: video({ id: "v1", status: "completed", progress: 1 }),
      is_live: false,
      frames_processed: 300,
      events_published: 300,
      progress: 1,
    };
    getVideoStatus.mockResolvedValue(status);
    const report: VideoAnalysisReportResponse = {
      video: video({ id: "v1", status: "completed", progress: 1 }),
      runtime: {
        status: "completed",
        progress: 1,
        frames_processed: 300,
        events_published: 300,
        frame_count: 300,
        duration_seconds: 12,
        fps: 25,
        started_at: "2026-01-01T00:00:00Z",
        completed_at: "2026-01-01T00:00:10Z",
      },
      dashboard: null,
      business: null,
      recommendations: null,
    };
    getVideoReport.mockResolvedValue(report);

    renderPage();

    const user = userEvent.setup();
    await user.click(await screen.findByText("entrance.mp4"));

    expect(await screen.findByText(/analysis report/i)).toBeInTheDocument();
    await waitFor(() => expect(getVideoReport).toHaveBeenCalledWith("v1"));
    expect(screen.getByRole("button", { name: /open dashboard/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open recommendations/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /open analytics/i })).toBeInTheDocument();
  });
});
