import { Component, type ReactNode } from "react"

type Props = { children: ReactNode }
type State = { error: Error | null }

/**
 * Tránh “màn hình trắng” khi một component con throw — hiện thông báo + stack để debug (dev).
 */
export default class AppErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  render() {
    if (this.state.error) {
      const e = this.state.error
      return (
        <div className="min-h-screen flex flex-col items-center justify-center bg-slate-50 p-6 text-center">
          <h1 className="text-lg font-semibold text-slate-900">Ứng dụng gặp lỗi</h1>
          <p className="mt-2 max-w-lg text-sm text-slate-600">
            Một thành phần giao diện đã dừng đột ngột. Mở <strong>F12 → Console</strong> để xem chi tiết, hoặc
            tải lại trang sau khi sửa mã nguồn.
          </p>
          <pre className="mt-4 max-w-2xl w-full overflow-auto rounded-lg border border-slate-200 bg-white p-4 text-left text-xs text-rose-700">
            {e.message}
            {import.meta.env.DEV && e.stack ? `\n\n${e.stack}` : ""}
          </pre>
          <button
            type="button"
            className="mt-4 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            onClick={() => window.location.reload()}
          >
            Tải lại trang
          </button>
        </div>
      )
    }
    return this.props.children
  }
}
