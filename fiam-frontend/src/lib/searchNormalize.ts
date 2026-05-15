/**
 * Chuẩn hoá chuỗi để tìm kiếm tiếng Việt:
 * - NFC/NFD không ảnh hưởng sau khi bỏ dấu kết hợp
 * - Bỏ dấu, xử lý đ/Đ, gộp khoảng trắng
 */
export function foldSearchKey(s: string): string {
  if (!s) return ""
  try {
    let t = s.normalize("NFD").replace(/\p{M}/gu, "")
    t = t.replace(/đ/gi, "d")
    return t
      .toLowerCase()
      .replace(/\s+/g, " ")
      .trim()
  } catch {
    return s
      .toLowerCase()
      .replace(/\s+/g, " ")
      .trim()
  }
}

/** Mọi từ trong query đều xuất hiện trong target (sau khi fold) — linh hoạt hơn includes một khối */
export function matchesVnSearch(
  query: string,
  fields: (string | null | undefined)[]
): boolean {
  const q = foldSearchKey(query)
  if (!q) return true
  const haystack = fields.map((f) => foldSearchKey(f ?? "")).join(" ")
  const words = q.split(" ").filter(Boolean)
  return words.every((w) => haystack.includes(w))
}
