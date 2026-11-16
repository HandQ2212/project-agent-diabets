/** Phản hồi HTTP không thành công; `detail` là trường lỗi của API (nếu có). */
export class HttpError extends Error {
  constructor(public status: number, public detail?: unknown) {
    super(`HTTP ${status}`);
  }
}

/** Luồng trả lời kết thúc mà không có sự kiện `done`. */
export class StreamInterrupted extends Error {}

/** Máy chủ gửi sự kiện `error` trong luồng trả lời. */
export class StreamFailed extends Error {}

export const ERR_NETWORK = 'Không kết nối được tới máy chủ. Hãy kiểm tra kết nối rồi bấm Thử lại.';
export const ERR_SERVER = 'Hệ thống đang gặp sự cố. Vui lòng thử lại sau ít phút.';
export const ERR_INTERRUPTED = 'Kết nối bị gián đoạn. Phần đã nhận được giữ nguyên, bấm Thử lại để hỏi lại.';
export const ERR_RATE = 'Bạn gửi quá nhanh. Vui lòng đợi một chút rồi thử lại.';
export const ERR_GENERIC = 'Chưa xử lý được yêu cầu. Vui lòng thử lại.';

/** Chuyển mọi lỗi thành thông điệp tiếng Việt; không bao giờ lộ `e.message` thô. */
export function friendlyError(e: unknown): string {
  if (e instanceof StreamInterrupted) return ERR_INTERRUPTED;
  if (e instanceof TypeError) return ERR_NETWORK;
  if (e instanceof SyntaxError || e instanceof StreamFailed) return ERR_SERVER;
  if (e instanceof HttpError) {
    if (e.status === 429) return ERR_RATE;
    if (e.status >= 500) return ERR_SERVER;
  }
  return ERR_GENERIC;
}

/** `received`: đã hiện một phần câu trả lời → lỗi giữa chừng được báo là gián đoạn. */
export function chatErrorMessage(e: unknown, received: boolean): string {
  if ((e instanceof StreamFailed || e instanceof TypeError) && received) return ERR_INTERRUPTED;
  return friendlyError(e);
}

export async function readDetail(r: Response): Promise<unknown> {
  try {
    return (await r.json()).detail;
  } catch {
    return undefined;
  }
}
