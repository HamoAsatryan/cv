import { api } from "@/lib/api/client";
import { ApiError, NetworkError, type ApiErrorBody } from "@/lib/api/errors";
import { tokenStore } from "@/lib/api/tokenStore";
import { API } from "@/lib/config";
import type {
  UploadedVideoResponse,
  VideoAnalysisReportResponse,
  VideoAnalysisStatusResponse,
} from "@/types/api";

export function listVideos(projectId: string): Promise<UploadedVideoResponse[]> {
  return api.get<UploadedVideoResponse[]>("videos", "/videos", {
    query: { project_id: projectId },
  });
}

export function getVideo(videoId: string): Promise<UploadedVideoResponse> {
  return api.get<UploadedVideoResponse>("videos", `/videos/${videoId}`);
}

export function getVideoStatus(videoId: string): Promise<VideoAnalysisStatusResponse> {
  return api.get<VideoAnalysisStatusResponse>("videos", `/videos/${videoId}/status`);
}

export function getVideoReport(videoId: string): Promise<VideoAnalysisReportResponse> {
  return api.get<VideoAnalysisReportResponse>("videos", `/videos/${videoId}/report`);
}

export function startVideo(videoId: string): Promise<VideoAnalysisStatusResponse> {
  return api.post<VideoAnalysisStatusResponse>("videos", `/videos/${videoId}/start`);
}

export function cancelVideo(videoId: string): Promise<VideoAnalysisStatusResponse> {
  return api.post<VideoAnalysisStatusResponse>("videos", `/videos/${videoId}/cancel`);
}

export function restartVideo(videoId: string): Promise<VideoAnalysisStatusResponse> {
  return api.post<VideoAnalysisStatusResponse>("videos", `/videos/${videoId}/restart`);
}

export function deleteVideo(videoId: string): Promise<void> {
  return api.del<void>("videos", `/videos/${videoId}`);
}

export interface UploadVideoInput {
  projectId: string;
  file: File;
  /** Optional progress callback in the range [0, 1]. */
  onProgress?: (fraction: number) => void;
}

/**
 * Upload a video file as multipart/form-data.
 *
 * The shared JSON client cannot carry a file body, so this uses XHR directly
 * (for upload-progress events) while reusing the same auth token and error
 * envelope as the rest of the client.
 */
export function uploadVideo(input: UploadVideoInput): Promise<UploadedVideoResponse> {
  const { projectId, file, onProgress } = input;
  const form = new FormData();
  form.append("project_id", projectId);
  form.append("file", file, file.name);

  return new Promise<UploadedVideoResponse>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API.videos}/videos`);
    const token = tokenStore.getAccess();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);

    xhr.upload.onprogress = (event) => {
      if (onProgress && event.lengthComputable) {
        onProgress(event.loaded / event.total);
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(1);
        resolve(JSON.parse(xhr.responseText) as UploadedVideoResponse);
        return;
      }
      let body: ApiErrorBody | null = null;
      let message = `Upload failed (${xhr.status})`;
      try {
        body = JSON.parse(xhr.responseText) as ApiErrorBody;
        if (typeof body.detail === "string") message = body.detail;
      } catch {
        // non-JSON error body
      }
      reject(new ApiError(xhr.status, message, body?.error_type ?? "ApiError", body));
    };
    xhr.onerror = () => reject(new NetworkError());
    xhr.send(form);
  });
}
