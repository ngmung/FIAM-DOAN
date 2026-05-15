import { Outlet } from "react-router-dom"
import PlatformSidebar from "@/components/layout/PlatformSidebar"
import PlatformTopBar from "@/components/layout/PlatformTopBar"

export default function PlatformShell() {
  return (
    <div className="flex h-screen w-full min-h-0 bg-[#eef0f6]">
      <PlatformSidebar />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        <PlatformTopBar />
        <main className="flex-1 overflow-auto p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
