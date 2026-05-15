import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import "./index.css"
import App from "./App.tsx"
import AppErrorBoundary from "@/components/AppErrorBoundary"

// Tạo QueryClient với config mặc định
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60 * 1000,        // 1 phút
      gcTime: 5 * 60 * 1000,       // 5 phút (cache time)
      retry: 1,                     // retry 1 lần khi fail
      refetchOnWindowFocus: false,  // không refetch khi tab focus
    },
    mutations: {
      retry: 0,
    },
  },
})

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </AppErrorBoundary>
  </StrictMode>
)