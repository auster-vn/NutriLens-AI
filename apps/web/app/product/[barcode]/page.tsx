import { ProductDetailPanel } from "@/components/ProductDetailPanel";

export default async function ProductPage({ params, searchParams }: {
  params: Promise<{ barcode: string }>;
  searchParams: Promise<{ version?: string }>;
}) {
  const [{ barcode }, { version }] = await Promise.all([params, searchParams]);
  return <ProductDetailPanel key={barcode + (version ?? "")} barcode={barcode} version={version} />;
}
