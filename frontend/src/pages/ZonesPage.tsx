import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import {
  Copy,
  Eye,
  EyeOff,
  Grid3x3,
  Map as MapIcon,
  MousePointer2,
  PencilRuler,
  Plus,
  Save,
  Trash2,
  Undo2,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { FormField } from "@/components/common/FormField";
import { StatusBadge } from "@/components/common/StatusBadge";
import { ConfirmDialog } from "@/components/common/ConfirmDialog";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/states";
import { NoProjectNotice } from "@/components/common/NoProjectNotice";
import { toast } from "@/components/ui/sonner";
import { cn } from "@/lib/utils";
import { zoneTypeColors, zoneTypeLabels } from "@/lib/labels";
import { useActiveProject } from "@/features/projects/useActiveProject";
import { useCameras } from "@/features/cameras/queries";
import { fetchCameraSnapshotUrl } from "@/features/cameras/camerasApi";
import {
  useCloneZone,
  useCreateZone,
  useDeleteZone,
  useToggleZone,
  useUpdateZone,
  useZones,
} from "@/features/zones/queries";
import { ZoneCanvas, type EditorMode } from "@/features/zones/editor/ZoneCanvas";
import { LeafletZoneMap } from "@/features/zones/editor/LeafletZoneMap";
import { polygonArea } from "@/features/zones/editor/geometry";
import type { ZonePoint, ZoneResponse, ZoneType } from "@/types/api";

const DEFAULT_SQUARE: ZonePoint[] = [
  { x: 0.35, y: 0.35 },
  { x: 0.65, y: 0.35 },
  { x: 0.65, y: 0.65 },
  { x: 0.35, y: 0.65 },
];

interface DraftMeta {
  name: string;
  type: ZoneType;
  enabled: boolean;
}

export function ZonesPage() {
  const { activeProjectId } = useActiveProject();
  const params = useParams<{ cameraId?: string }>();
  const cameras = useCameras(activeProjectId);
  const [cameraId, setCameraId] = useState<string | null>(params.cameraId ?? null);

  useEffect(() => {
    if (params.cameraId) setCameraId(params.cameraId);
  }, [params.cameraId]);

  useEffect(() => {
    if (!cameraId && cameras.data && cameras.data.length > 0) setCameraId(cameras.data[0].id);
  }, [cameras.data, cameraId]);

  if (!activeProjectId) {
    return (
      <div className="space-y-6">
        <PageHeader title="Zones" description="Define detection zones on each camera frame." />
        <NoProjectNotice />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Zone Editor"
        description="Draw and manage detection polygons over the camera frame."
        actions={
          <Select value={cameraId ?? undefined} onValueChange={setCameraId}>
            <SelectTrigger className="w-56" aria-label="Camera">
              <SelectValue placeholder="Select a camera" />
            </SelectTrigger>
            <SelectContent>
              {(cameras.data ?? []).map((c) => (
                <SelectItem key={c.id} value={c.id}>
                  {c.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
      />

      {cameras.isLoading ? (
        <LoadingState />
      ) : (cameras.data?.length ?? 0) === 0 ? (
        <EmptyState icon={MapIcon} title="No cameras" description="Add a camera before defining zones." />
      ) : cameraId ? (
        <ZoneEditorWorkspace cameraId={cameraId} />
      ) : null}
    </div>
  );
}

function ZoneEditorWorkspace({ cameraId }: { cameraId: string }) {
  const zonesQuery = useZones(cameraId);
  const createZone = useCreateZone(cameraId);
  const updateZone = useUpdateZone(cameraId);
  const deleteZone = useDeleteZone(cameraId);
  const toggleZone = useToggleZone(cameraId);
  const cloneZone = useCloneZone(cameraId);

  const zones = useMemo(() => zonesQuery.data ?? [], [zonesQuery.data]);

  const [frameUrl, setFrameUrl] = useState<string | null>(null);
  useEffect(() => {
    let objectUrl: string | null = null;
    const controller = new AbortController();
    setFrameUrl(null);
    fetchCameraSnapshotUrl(cameraId, controller.signal)
      .then((url) => {
        objectUrl = url;
        setFrameUrl(url);
      })
      .catch(() => {
        /* no snapshot available (e.g. source unreadable) — fall back to grid */
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [cameraId]);

  const [mode, setMode] = useState<EditorMode>("view");
  const [snap, setSnap] = useState(true);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draft, setDraft] = useState<ZonePoint[]>([]);
  const [meta, setMeta] = useState<DraftMeta>({ name: "", type: "custom", enabled: true });
  const [deleting, setDeleting] = useState<ZoneResponse | null>(null);

  const editingColor = zoneTypeColors[meta.type];

  const beginNew = () => {
    setSelectedId(null);
    setDraft(DEFAULT_SQUARE);
    setMeta({ name: "", type: "custom", enabled: true });
    setMode("edit");
  };

  const beginDraw = () => {
    setSelectedId(null);
    setDraft([]);
    setMeta({ name: "", type: "custom", enabled: true });
    setMode("draw");
  };

  const selectZone = (zone: ZoneResponse) => {
    setSelectedId(zone.id);
    setDraft(zone.polygon);
    setMeta({ name: zone.name, type: zone.type, enabled: zone.is_enabled });
    setMode("edit");
  };

  const cancelEditing = () => {
    setSelectedId(null);
    setDraft([]);
    setMode("view");
  };

  const canSave = draft.length >= 3 && meta.name.trim().length > 0;

  const save = async () => {
    if (!canSave) {
      toast.error("A zone needs a name and at least 3 vertices.");
      return;
    }
    const settings = { color: editingColor, priority: 0, metadata: {} };
    try {
      if (selectedId) {
        await updateZone.mutateAsync({
          id: selectedId,
          input: { name: meta.name, type: meta.type, polygon: draft, enabled: meta.enabled, settings },
        });
      } else {
        await createZone.mutateAsync({
          camera_id: cameraId,
          name: meta.name,
          type: meta.type,
          polygon: draft,
          enabled: meta.enabled,
          settings,
        });
      }
      cancelEditing();
    } catch {
      /* handled by mutation onError */
    }
  };

  const saving = createZone.isPending || updateZone.isPending;

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
          <CardTitle className="text-base">Frame</CardTitle>
          <EditorToolbar
            mode={mode}
            snap={snap}
            onSnapChange={setSnap}
            onDraw={beginDraw}
            onSquare={beginNew}
            hasDraft={draft.length > 0}
            onClear={() => setDraft([])}
          />
        </CardHeader>
        <CardContent>
          <Tabs defaultValue="editor">
            <TabsList>
              <TabsTrigger value="editor">
                <PencilRuler className="mr-1.5 h-3.5 w-3.5" /> Editor
              </TabsTrigger>
              <TabsTrigger value="map">
                <MapIcon className="mr-1.5 h-3.5 w-3.5" /> Map view
              </TabsTrigger>
            </TabsList>
            <TabsContent value="editor">
              <ZoneCanvas
                zones={zones}
                editingZoneId={selectedId}
                draft={draft}
                onDraftChange={setDraft}
                mode={mode}
                color={editingColor}
                snap={snap}
                backgroundUrl={frameUrl}
              />
              <p className="mt-2 text-xs text-muted-foreground">
                {mode === "draw"
                  ? "Click to place vertices. Scroll to zoom, drag to pan."
                  : mode === "edit"
                    ? "Drag vertices to reshape. Click an edge dot to insert; press Delete on a dragged vertex to remove."
                    : "Pick a zone or start a new one. Scroll to zoom, drag to pan."}
              </p>
            </TabsContent>
            <TabsContent value="map">
              <LeafletZoneMap zones={zones} />
            </TabsContent>
          </Tabs>
        </CardContent>
      </Card>

      <div className="space-y-4">
        {mode !== "view" && (
          <Card>
            <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
              <CardTitle className="text-base">{selectedId ? "Edit zone" : "New zone"}</CardTitle>
              <Button variant="ghost" size="icon" aria-label="Cancel" onClick={cancelEditing}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              <FormField label="Name" htmlFor="zone-name">
                <Input
                  id="zone-name"
                  value={meta.name}
                  onChange={(e) => setMeta((m) => ({ ...m, name: e.target.value }))}
                  placeholder="Checkout queue"
                />
              </FormField>
              <FormField label="Type">
                <Select value={meta.type} onValueChange={(v) => setMeta((m) => ({ ...m, type: v as ZoneType }))}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(Object.keys(zoneTypeLabels) as ZoneType[]).map((t) => (
                      <SelectItem key={t} value={t}>
                        <span className="flex items-center gap-2">
                          <span className="h-2.5 w-2.5 rounded-full" style={{ background: zoneTypeColors[t] }} />
                          {zoneTypeLabels[t]}
                        </span>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>
              <div className="flex items-center justify-between rounded-md border border-border p-3">
                <span className="text-sm">Enabled</span>
                <Switch checked={meta.enabled} onCheckedChange={(v) => setMeta((m) => ({ ...m, enabled: v }))} />
              </div>
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span>{draft.length} vertices</span>
                <span>area {(polygonArea(draft) * 100).toFixed(1)}%</span>
              </div>
              <div className="flex gap-2">
                <Button className="flex-1" disabled={!canSave || saving} onClick={save}>
                  <Save className="h-4 w-4" /> {saving ? "Saving…" : "Save zone"}
                </Button>
                {draft.length > 0 && (
                  <Button variant="outline" size="icon" aria-label="Reset shape" onClick={() => setDraft(DEFAULT_SQUARE)}>
                    <Undo2 className="h-4 w-4" />
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <CardTitle className="text-base">Zones</CardTitle>
            <Button size="sm" variant="outline" onClick={beginNew}>
              <Plus className="h-4 w-4" /> New
            </Button>
          </CardHeader>
          <CardContent className="space-y-2">
            {zonesQuery.isLoading ? (
              <LoadingState className="py-6" />
            ) : zonesQuery.isError ? (
              <ErrorState error={zonesQuery.error} onRetry={() => zonesQuery.refetch()} />
            ) : zones.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">No zones on this camera yet.</p>
            ) : (
              zones.map((zone) => (
                <div
                  key={zone.id}
                  className={cn(
                    "flex items-center gap-3 rounded-md border p-2.5 transition-colors",
                    selectedId === zone.id ? "border-primary bg-primary/5" : "border-border hover:bg-accent",
                  )}
                >
                  <button className="flex min-w-0 flex-1 items-center gap-2 text-left" onClick={() => selectZone(zone)}>
                    <span
                      className="h-3 w-3 shrink-0 rounded-full"
                      style={{ background: zone.settings.color ?? zoneTypeColors[zone.type] }}
                    />
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">{zone.name}</span>
                      <span className="block text-xs text-muted-foreground">{zoneTypeLabels[zone.type]}</span>
                    </span>
                  </button>
                  <StatusBadge tone={zone.is_enabled ? "success" : "muted"} label={zone.is_enabled ? "Active" : "Off"} dot={false} />
                  <div className="flex items-center">
                    <IconAction
                      label={zone.is_enabled ? "Disable" : "Enable"}
                      onClick={() => toggleZone.mutate({ id: zone.id, enabled: !zone.is_enabled })}
                    >
                      {zone.is_enabled ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </IconAction>
                    <IconAction label="Clone" onClick={() => cloneZone.mutate({ id: zone.id })}>
                      <Copy className="h-4 w-4" />
                    </IconAction>
                    <IconAction label="Delete" onClick={() => setDeleting(zone)}>
                      <Trash2 className="h-4 w-4 text-destructive" />
                    </IconAction>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title={`Delete "${deleting?.name}"?`}
        description="This removes the zone permanently."
        confirmLabel="Delete"
        destructive
        loading={deleteZone.isPending}
        onConfirm={() => {
          if (deleting)
            deleteZone.mutate(deleting.id, {
              onSuccess: () => {
                if (selectedId === deleting.id) cancelEditing();
                setDeleting(null);
              },
            });
        }}
      />
    </div>
  );
}

function EditorToolbar({
  mode,
  snap,
  onSnapChange,
  onDraw,
  onSquare,
  hasDraft,
  onClear,
}: {
  mode: EditorMode;
  snap: boolean;
  onSnapChange: (v: boolean) => void;
  onDraw: () => void;
  onSquare: () => void;
  hasDraft: boolean;
  onClear: () => void;
}) {
  return (
    <div className="flex items-center gap-1">
      <Tooltip>
        <TooltipTrigger asChild>
          <Button variant={mode === "draw" ? "default" : "outline"} size="icon" onClick={onDraw} aria-label="Draw polygon">
            <MousePointer2 className="h-4 w-4" />
          </Button>
        </TooltipTrigger>
        <TooltipContent>Freehand draw</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button variant="outline" size="icon" onClick={onSquare} aria-label="New square zone">
            <PencilRuler className="h-4 w-4" />
          </Button>
        </TooltipTrigger>
        <TooltipContent>Start from a square</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            variant={snap ? "default" : "outline"}
            size="icon"
            onClick={() => onSnapChange(!snap)}
            aria-label="Toggle snap to grid"
          >
            <Grid3x3 className="h-4 w-4" />
          </Button>
        </TooltipTrigger>
        <TooltipContent>Snap to grid</TooltipContent>
      </Tooltip>
      {hasDraft && (
        <Button variant="ghost" size="icon" onClick={onClear} aria-label="Clear draft">
          <X className="h-4 w-4" />
        </Button>
      )}
    </div>
  );
}

function IconAction({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onClick} aria-label={label}>
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

export default ZonesPage;
