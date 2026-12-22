// Cevap uzadıkça sayfayı en altta tutar. Kullanıcı yukarı kaydırırsa onu geri çekmez,
// yeniden en alta inince takip kendiliğinden başlar. Üste eski mesajlar eklenince de kullanıcının
// okuduğu satır yerinde kalır.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

// Kullanıcı en alta bu kadar yaklaşınca takip başlar.
const NEAR_PX = 60;

// firstKey: en üstteki mesajın anahtarı.
export function useFollowBottom(firstKey: string | undefined) {
  const boxRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const followingRef = useRef(true);
  // Üste ekleme yapılmadan hemen önce, görünen yerin sayfanın sonuna uzaklığı.
  const fromEndRef = useRef<number | null>(null);
  const [isFollowing, setIsFollowing] = useState(true);

  const follow = useCallback((value: boolean) => {
    followingRef.current = value;
    setIsFollowing(value);
  }, []);

  const toBottom = useCallback(() => {
    follow(true);
    boxRef.current?.scrollTo({ top: boxRef.current.scrollHeight });
  }, [follow]);

  const holdPlace = useCallback(() => {
    const box = boxRef.current;
    if (box) fromEndRef.current = box.scrollHeight - box.scrollTop;
  }, []);

  // Verilen mesajı ekranın üstüne getirir. Cevap akıyorsa bile ekran orada kalır.
  const showAt = useCallback(
    (element: Element) => {
      const box = boxRef.current;
      if (!box) return;
      follow(false);
      element.scrollIntoView({ block: "start" });
      follow(box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_PX);
    },
    [follow],
  );

  // Ekran çizilmeden önce çalışır, kullanıcı kaymayı görmez.
  useLayoutEffect(() => {
    const box = boxRef.current;
    if (!box || fromEndRef.current === null) return;
    box.scrollTop = box.scrollHeight - fromEndRef.current;
  }, [firstKey]);

  useEffect(() => {
    const box = boxRef.current;
    const content = contentRef.current;
    if (!box || !content) return;

    let lastTop = box.scrollTop;
    const onScroll = () => {
      const gap = box.scrollHeight - box.scrollTop - box.clientHeight;
      const isGoingUp = box.scrollTop < lastTop;
      lastTop = box.scrollTop;
      // Takibi yalnızca yukarı kaydırmak durdurur. Uzaklığa bakılsaydı, bir anda eklenen uzun bir
      // kod bloğu da kullanıcı yukarı çıkmış gibi görünürdü.
      follow(isGoingUp ? gap < 1 : followingRef.current || gap < NEAR_PX);
    };
    // Cevap uzayınca ve yazı kutusu büyüyüp mesajlara kalan yeri daraltınca çalışır.
    const observer = new ResizeObserver(() => {
      if (followingRef.current) box.scrollTop = box.scrollHeight;
    });
    box.addEventListener("scroll", onScroll, { passive: true });
    observer.observe(box);
    observer.observe(content);
    return () => {
      box.removeEventListener("scroll", onScroll);
      observer.disconnect();
    };
  }, [follow]);

  return { boxRef, contentRef, isFollowing, toBottom, holdPlace, showAt };
}
