import { z } from "zod";

export const UserSettingsListItemSchema = z.object({
  id: z.number(),
  label: z.string(),
});
export const UserSettingsListSchema = z.array(UserSettingsListItemSchema);
export type UserSettingsListItem = z.infer<typeof UserSettingsListItemSchema>;
export type UserSettingsList = UserSettingsListItem[];

export const UserSettingsSchema = z.object({
  id: z.number(),
  userId: z.number(),
  label: z.string(),
  officeRetentionSensitivity: z.number(),
  socialInfluenceSusceptibility: z.number(),
  abstentionThreshold: z.number(),
  dataUpdateFrequency: z.number(),
  legislativePathProbability: z.number(),
});
export type UserSettings = z.infer<typeof UserSettingsSchema>;
