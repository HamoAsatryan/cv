import { api } from "@/lib/api/client";
import type { ProcessingJobResponse, ProcessingStatusResponse, ProfileName } from "@/types/api";

export function listJobs(projectId: string, cameraId?: string): Promise<ProcessingJobResponse[]> {
  return api.get<ProcessingJobResponse[]>("processing", "/processing/jobs", {
    query: { project_id: projectId, camera_id: cameraId },
  });
}

export function getJob(jobId: string): Promise<ProcessingJobResponse> {
  return api.get<ProcessingJobResponse>("processing", `/processing/jobs/${jobId}`);
}

export function getJobStatus(jobId: string): Promise<ProcessingStatusResponse> {
  return api.get<ProcessingStatusResponse>("processing", `/processing/jobs/${jobId}/status`);
}

export interface CreateJobInput {
  camera_id: string;
  name: string;
  profile?: ProfileName;
}

export function createJob(input: CreateJobInput): Promise<ProcessingJobResponse> {
  return api.post<ProcessingJobResponse>("processing", "/processing/jobs", input);
}

export function startJob(jobId: string): Promise<ProcessingStatusResponse> {
  return api.post<ProcessingStatusResponse>("processing", `/processing/jobs/${jobId}/start`);
}

export function stopJob(jobId: string): Promise<ProcessingStatusResponse> {
  return api.post<ProcessingStatusResponse>("processing", `/processing/jobs/${jobId}/stop`);
}

export function restartJob(jobId: string): Promise<ProcessingStatusResponse> {
  return api.post<ProcessingStatusResponse>("processing", `/processing/jobs/${jobId}/restart`);
}
