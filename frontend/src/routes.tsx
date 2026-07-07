import { Route, Routes } from "react-router-dom";
import { AppLayout } from "@/components/layout/AppLayout";
import { ProtectedRoute } from "@/features/auth/ProtectedRoute";
import { LoginPage } from "@/pages/LoginPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { RecommendationsPage } from "@/pages/RecommendationsPage";
import { BusinessRulesPage } from "@/pages/BusinessRulesPage";
import { CamerasPage } from "@/pages/CamerasPage";
import { ZonesPage } from "@/pages/ZonesPage";
import { ProcessingPage } from "@/pages/ProcessingPage";
import { VideosPage } from "@/pages/VideosPage";
import { OrganizationsPage } from "@/pages/OrganizationsPage";
import { ProjectsPage } from "@/pages/ProjectsPage";
import { RuntimePage } from "@/pages/RuntimePage";
import { HealthPage } from "@/pages/HealthPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { NotFoundPage } from "@/pages/NotFoundPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="recommendations" element={<RecommendationsPage />} />
          <Route path="business-rules" element={<BusinessRulesPage />} />
          <Route path="cameras" element={<CamerasPage />} />
          <Route path="zones" element={<ZonesPage />} />
          <Route path="zones/:cameraId" element={<ZonesPage />} />
          <Route path="processing" element={<ProcessingPage />} />
          <Route path="videos" element={<VideosPage />} />
          <Route path="organizations" element={<OrganizationsPage />} />
          <Route path="projects" element={<ProjectsPage />} />
          <Route path="runtime" element={<RuntimePage />} />
          <Route path="health" element={<HealthPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
