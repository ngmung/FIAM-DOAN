import * as XLSX from "xlsx"

export type UploadPreviewResult = {
  rowCount: number
  validRows: number
  warnRows: number
  errRows: number
  rowHealthPct: number
  strictQualityPct: number
  /** Cột hiển thị mặc định (đã lọc cột ~trống / spacer) */
  columns: string[]
  /** Cột đã ẩn: ≥90% ô trống trên mẫu quét, hoặc cột phụ/spacer ≥75% trống */
  hiddenSparseLabels: string[]
  sampleRows: Record<string, string>[]
  /** Số dòng metadata MISA đã bỏ qua phía trên header thực (0 = không bỏ). */
  skippedRows: number
}

const MAX_ROWS_FOR_NULL_SCAN = 5000

/**
 * MISA report formats where row 0 is not the data header.
 * keywords:  cell values that must appear in the header row
 * minMatch:  how many keywords must match
 * minCells:  minimum non-empty cells in the row (guards against sparse title rows)
 */
const MISA_HEADER_SIGNATURES = [
  // Chi tiết công nợ phải thu khách hàng — headers at row 7
  { keywords: ["Ngày hạch toán", "Diễn giải", "TK công nợ"], minMatch: 2, minCells: 3 },
  // Công nợ tuổi nợ / aging pivot — headers at row 2 (first col is section label)
  { keywords: ["PHÂN TÍCH CÔNG NỢ"], minMatch: 1, minCells: 4 },
]

/**
 * Scan the first 15 rows of a worksheet for the first row that matches a
 * known MISA header signature. Returns the 0-based row index of that row,
 * or 0 if no signature matches (meaning row 0 is already the header).
 */
export function detectMisaHeaderRow(sheet: XLSX.WorkSheet): number {
  const ref = sheet["!ref"]
  if (!ref) return 0
  const { s, e } = XLSX.utils.decode_range(ref)
  const maxRow = Math.min(e.r, 14)

  for (let r = s.r; r <= maxRow; r++) {
    const cellValues: string[] = []
    for (let c = s.c; c <= e.c; c++) {
      const cell = sheet[XLSX.utils.encode_cell({ r, c })]
      if (cell?.v != null) {
        const v = String(cell.v).trim()
        if (v.length > 0) cellValues.push(v)
      }
    }

    for (const sig of MISA_HEADER_SIGNATURES) {
      if (cellValues.length < sig.minCells) continue
      const matchCount = sig.keywords.filter((kw) =>
        cellValues.some((v) => v.toUpperCase().includes(kw.toUpperCase()))
      ).length
      if (matchCount >= sig.minMatch) return r
    }
  }
  return 0
}

function isEmptyCell(v: unknown): boolean {
  if (v == null) return true
  const s = String(v).trim()
  return s.length === 0 || s.toLowerCase() === "nan"
}

function isAutoEmptyHeader(key: string): boolean {
  const k = key.trim()
  if (k === "") return true
  return /^_?_?EMPTY(_\d+)?$/i.test(k)
}

function isLikelySpacerLabel(label: string, raw: string): boolean {
  const t = label.trim()
  return (
    isAutoEmptyHeader(raw) ||
    t === "Không tên" ||
    /^Cột phụ(\s+\d+)?$/i.test(t) ||
    /^Cột phụ ·/i.test(t)
  )
}

function buildColumnLabels(rawKeys: string[]): Map<string, string> {
  const used = new Set<string>()
  const keyToLabel = new Map<string, string>()
  let unnamedSeq = 0

  for (let i = 0; i < rawKeys.length; i++) {
    const raw = rawKeys[i]
    let label: string
    if (isAutoEmptyHeader(raw)) {
      unnamedSeq += 1
      label = unnamedSeq === 1 ? "Không tên" : `Cột phụ ${unnamedSeq}`
    } else {
      label = raw.trim() || `Cột ${i + 1}`
    }
    let final = label
    let n = 1
    while (used.has(final)) {
      final = `${label} · ${++n}`
    }
    used.add(final)
    keyToLabel.set(raw, final)
  }

  return keyToLabel
}

function remapRow(
  row: Record<string, unknown>,
  rawCols: string[],
  keyToLabel: Map<string, string>
): Record<string, string> {
  const out: Record<string, string> = {}
  for (const raw of rawCols) {
    const label = keyToLabel.get(raw)
    if (!label) continue
    const val = row[raw]
    out[label] = val == null ? "" : String(val)
  }
  return out
}

function columnEmptyRatio(
  rows: Record<string, unknown>[],
  raw: string,
  scanLimit: number
): number {
  if (scanLimit <= 0) return 0
  let empty = 0
  for (let r = 0; r < scanLimit; r++) {
    if (isEmptyCell(rows[r][raw])) empty++
  }
  return empty / scanLimit
}

/** Phân tích nhanh sheet đầu — dùng cho xem trước & thống kê tương đối. */
export async function parseUploadPreview(file: File): Promise<UploadPreviewResult> {
  const buf = await file.arrayBuffer()
  const wb = XLSX.read(buf, { type: "array", cellDates: true })
  const name = wb.SheetNames[0]
  if (!name) {
    return {
      rowCount: 0,
      validRows: 0,
      warnRows: 0,
      errRows: 0,
      rowHealthPct: 0,
      strictQualityPct: 0,
      columns: [],
      hiddenSparseLabels: [],
      sampleRows: [],
      skippedRows: 0,
    }
  }
  const sheet = wb.Sheets[name]
  const skippedRows = detectMisaHeaderRow(sheet)
  const rows = XLSX.utils.sheet_to_json<Record<string, unknown>>(sheet, {
    defval: "",
    raw: false,
    ...(skippedRows > 0 ? { range: skippedRows } : {}),
  })

  const rawColumns =
    rows.length > 0
      ? Object.keys(rows[0] as object)
      : (() => {
          const ref = sheet["!ref"]
          if (!ref) return []
          const range = XLSX.utils.decode_range(ref)
          const firstR = range.s.r
          const hdrs: string[] = []
          for (let c = range.s.c; c <= range.e.c; c++) {
            const addr = XLSX.utils.encode_cell({ r: firstR, c })
            const cell = sheet[addr]
            hdrs.push(cell ? String(cell.v ?? "").trim() || `Cột ${c + 1}` : `Cột ${c + 1}`)
          }
          return hdrs
        })()

  let errRows = 0
  let warnRows = 0
  const vals = (o: Record<string, unknown>) => Object.values(o)

  for (const row of rows) {
    const v = vals(row as Record<string, unknown>)
    const allEmpty = v.every(isEmptyCell)
    if (allEmpty) {
      errRows += 1
      continue
    }
    const keyCount = rawColumns.length || v.length
    const emptyCount = v.filter(isEmptyCell).length
    if (emptyCount >= Math.max(1, Math.ceil(keyCount * 0.4))) errRows += 1
    else if (emptyCount > 0) warnRows += 1
  }

  const rowCount = rows.length
  const validRows = Math.max(0, rowCount - errRows - warnRows)
  const okishRows = Math.max(0, rowCount - errRows)
  const rowHealthPct = rowCount > 0 ? Math.round((okishRows / rowCount) * 1000) / 10 : 0
  const strictQualityPct = rowCount > 0 ? Math.round((validRows / rowCount) * 1000) / 10 : 0

  const keyToLabel = buildColumnLabels(rawColumns.length ? rawColumns : Object.keys(rows[0] ?? {}))

  const scanLimit = Math.min(rows.length, MAX_ROWS_FOR_NULL_SCAN)
  const hideFlags = rawColumns.map((raw) => {
    const label = keyToLabel.get(raw)!
    const ratio = columnEmptyRatio(rows, raw, scanLimit)
    const spacer = isLikelySpacerLabel(label, raw)
    return ratio >= 0.9 || (spacer && ratio >= 0.75)
  })

  const byDensity = rawColumns
    .map((raw, i) => ({ i, r: columnEmptyRatio(rows, raw, scanLimit) }))
    .sort((a, b) => a.r - b.r)

  let visibleIndices = rawColumns.map((_, i) => i).filter((i) => !hideFlags[i])
  if (visibleIndices.length === 0 && rawColumns.length > 0) {
    visibleIndices = [byDensity[0].i]
  }
  if (visibleIndices.length === 1 && rawColumns.length > 10) {
    const second = byDensity.find((x) => x.i !== visibleIndices[0])
    if (second) visibleIndices = [...visibleIndices, second.i]
  }

  const hiddenSparseLabels = rawColumns
    .map((raw, i) => ({ raw, i, label: keyToLabel.get(raw)! }))
    .filter(({ i }) => hideFlags[i] && !visibleIndices.includes(i))
    .map(({ label }) => label)

  const fullSample = rows
    .slice(0, 5)
    .map((row) => remapRow(row as Record<string, unknown>, rawColumns, keyToLabel))

  const columns = visibleIndices.map((i) => keyToLabel.get(rawColumns[i])!)
  const sampleRows = fullSample.map((row) => {
    const out: Record<string, string> = {}
    for (const raw of rawColumns) {
      const label = keyToLabel.get(raw)!
      out[label] = row[label] ?? ""
    }
    return out
  })

  return {
    rowCount,
    validRows,
    warnRows,
    errRows,
    rowHealthPct,
    strictQualityPct,
    columns: columns.length ? columns : Object.keys(sampleRows[0] ?? {}),
    hiddenSparseLabels,
    sampleRows,
    skippedRows,
  }
}
