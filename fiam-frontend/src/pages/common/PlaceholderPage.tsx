type Props = {
  title: string
  description?: string
}

export default function PlaceholderPage({ title, description }: Props) {
  return (
    <div className="max-w-2xl space-y-2">
      <h1 className="text-2xl font-bold text-gray-900">{title}</h1>
      <p className="text-sm text-gray-500">
        {description ?? "Trang đang được phát triển. Dữ liệu và chức năng sẽ được nối API sau."}
      </p>
    </div>
  )
}
