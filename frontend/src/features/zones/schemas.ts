import { z } from "zod";

export const zoneFormSchema = z.object({
  name: z.string().min(1, "Name is required").max(255),
  type: z.enum(["entry", "exit", "checkout", "aisle", "shelf", "promotion", "queue", "custom"]),
  color: z
    .string()
    .regex(/^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/, "Use a hex color like #22c55e")
    .optional()
    .or(z.literal("")),
  priority: z.coerce.number().int().min(0).max(100),
  enabled: z.boolean(),
});

export type ZoneFormValues = z.infer<typeof zoneFormSchema>;
