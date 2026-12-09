export function name(u: { name?: string }) {
  if (u.name !== undefined && u.name != null) return u.name.trim();
  return "";
}
