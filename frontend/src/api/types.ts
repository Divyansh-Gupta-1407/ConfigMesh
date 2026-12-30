/** Short names for the types generated from the API description. */
import type { components } from "./schema";

type Schemas = components["schemas"];

export type AuditEntry = Schemas["AuditEntryRead"];
export type ChangeType = Schemas["ChangeType"];
export type Comparison = Schemas["Comparison"];
export type Condition = Schemas["Condition-Input"];
export type ConnectionList = Schemas["ConnectionList"];
export type CurrentUser = Schemas["CurrentUserRead"];
export type DifferenceReason = Schemas["DifferenceReason"];
export type Environment = Schemas["EnvironmentRead"];
export type EnvironmentCreate = Schemas["EnvironmentCreate"];
export type EnvironmentUpdate = Schemas["EnvironmentUpdate"];
export type Flag = Schemas["FlagRead"];
export type FlagCreate = Schemas["FlagCreate"];
export type FlagState = Schemas["FlagStateRead"];
export type FlagStateUpdate = Schemas["FlagStateUpdate"];
export type FlagUpdate = Schemas["FlagUpdate"];
export type LoginRequest = Schemas["LoginRequest"];
export type Operator = Schemas["Operator"];
export type Organization = Schemas["OrganizationRead"];
export type OrganizationCreate = Schemas["OrganizationCreate"];
export type PasswordSetup = Schemas["PasswordSetup"];
export type Permission = Schemas["Permission"];
export type RollbackRequest = Schemas["RollbackRequest"];
export type RollbackResult = Schemas["RollbackResult"];
export type Rule = Schemas["Rule-Input"];
export type ValueType = Schemas["ValueType"];
export type Version = Schemas["VersionRead"];
export type VersionSummary = Schemas["VersionSummary"];

export interface Page<Item> {
  items: Item[];
  total: number;
}
