import React, {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

export interface ZoomableControls {
  zoom: number;
  zoomPercent: number;
  minZoom: number;
  maxZoom: number;
  canZoomIn: boolean;
  canZoomOut: boolean;
  setZoom: (zoom: number) => void;
  zoomIn: () => void;
  zoomOut: () => void;
  resetZoom: () => void;
  fitWidth: () => void;
  zoomAtPoint: (zoom: number, point?: { x: number; y: number }) => void;
}

interface ZoomableComponentProps {
  children?: React.ReactNode;
  initialZoom?: number;
  minZoom?: number;
  maxZoom?: number;
  zoomStep?: number;
  viewportRef?: React.RefObject<HTMLDivElement | null>;
  renderToolbar?: (controls: ZoomableControls) => React.ReactNode;
  renderControls?: (controls: ZoomableControls) => React.ReactNode;
}

const clamp = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value));

const ZoomableComponent: React.FC<ZoomableComponentProps> = ({
  children,
  initialZoom = 1,
  minZoom = 0.5,
  maxZoom = 3,
  zoomStep = 0.1,
  viewportRef,
  renderToolbar,
  renderControls,
}) => {
  const localViewportRef = useRef<HTMLDivElement | null>(null);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const zoomRef = useRef(initialZoom);
  const zoomSessionRef = useRef<{
    point: { x: number; y: number };
    localX: number;
    localY: number;
    contentWidth: number;
    contentHeight: number;
  } | null>(null);
  const pendingAnchorRef = useRef<{
    point: { x: number; y: number };
    localX: number;
    localY: number;
    contentWidth: number;
    contentHeight: number;
  } | null>(null);
  const pointersRef = useRef<Map<number, { x: number; y: number }>>(new Map());
  const pinchStateRef = useRef<{
    startDistance: number;
    startZoom: number;
  } | null>(null);
  const lastPointerPointRef = useRef<{ x: number; y: number } | null>(null);
  const panStateRef = useRef<{
    lastX: number;
    lastY: number;
  } | null>(null);
  const [zoom, setZoomState] = useState(initialZoom);

  const getScrollContainer = useCallback(() => localViewportRef.current, []);

  useEffect(() => {
    zoomRef.current = zoom;
  }, [zoom]);

  useEffect(() => {
    if (viewportRef) {
      viewportRef.current = localViewportRef.current;
    }
  }, [viewportRef]);

  useEffect(() => {
    const viewport = localViewportRef.current;
    if (!viewport) {
      return;
    }

    const preventGestureZoom = (event: Event) => {
      event.preventDefault();
    };

    viewport.addEventListener('gesturestart', preventGestureZoom, { passive: false });
    viewport.addEventListener('gesturechange', preventGestureZoom, { passive: false });
    viewport.addEventListener('gestureend', preventGestureZoom, { passive: false });

    return () => {
      viewport.removeEventListener('gesturestart', preventGestureZoom);
      viewport.removeEventListener('gesturechange', preventGestureZoom);
      viewport.removeEventListener('gestureend', preventGestureZoom);
    };
  }, []);

  const setZoom = useCallback((nextZoom: number) => {
    setZoomState(clamp(Number(nextZoom.toFixed(2)), minZoom, maxZoom));
  }, [maxZoom, minZoom]);

  const startZoomSession = useCallback(
    (point: { x: number; y: number }) => {
      const viewport = getScrollContainer();
      const content = contentRef.current;
      if (!viewport || !content) {
        return null;
      }

      const contentRect = content.getBoundingClientRect();
      const offsetLeft = content.offsetLeft;
      const offsetTop = content.offsetTop;
      const session = {
        point,
        localX: point.x + viewport.scrollLeft - offsetLeft,
        localY: point.y + viewport.scrollTop - offsetTop,
        contentWidth: contentRect.width,
        contentHeight: contentRect.height,
      };

      zoomSessionRef.current = session;
      return session;
    },
    [getScrollContainer]
  );

  const zoomAtPoint = useCallback(
    (
      nextZoom: number,
      point?: { x: number; y: number },
      reuseSession: boolean = false
    ) => {
      const clampedZoom = clamp(Number(nextZoom.toFixed(2)), minZoom, maxZoom);
      const session =
        reuseSession && zoomSessionRef.current
          ? zoomSessionRef.current
          : point
            ? startZoomSession(point)
            : null;

      if (!session || clampedZoom === zoomRef.current) {
        setZoomState(clampedZoom);
        return;
      }

      pendingAnchorRef.current = {
        point: session.point,
        localX: session.localX,
        localY: session.localY,
        contentWidth: session.contentWidth,
        contentHeight: session.contentHeight,
      };
      setZoomState(clampedZoom);
    },
    [maxZoom, minZoom, startZoomSession]
  );

  useLayoutEffect(() => {
    const viewport = getScrollContainer();
    const content = contentRef.current;
    const pendingAnchor = pendingAnchorRef.current;

    if (!viewport || !content || !pendingAnchor) {
      return;
    }

    const {
      point,
      localX,
      localY,
      contentWidth,
      contentHeight,
    } = pendingAnchor;
    const contentRect = content.getBoundingClientRect();
    const offsetLeft = content.offsetLeft;
    const offsetTop = content.offsetTop;
    const scaleX =
      contentWidth > 0 ? contentRect.width / contentWidth : 1;
    const scaleY =
      contentHeight > 0 ? contentRect.height / contentHeight : 1;
    const nextScrollLeft = Math.max(0, offsetLeft + localX * scaleX - point.x);
    const nextScrollTop = Math.max(0, offsetTop + localY * scaleY - point.y);

    viewport.scrollLeft = nextScrollLeft;
    viewport.scrollTop = nextScrollTop;
    pendingAnchorRef.current = null;
  }, [getScrollContainer, zoom]);

  const getViewportPoint = useCallback((clientX: number, clientY: number) => {
    const viewport = getScrollContainer();
    if (!viewport) {
      return undefined;
    }

    const rect = viewport.getBoundingClientRect();
    return {
      x: clientX - rect.left,
      y: clientY - rect.top,
    };
  }, [getScrollContainer]);

  const getZoomAnchorPoint = useCallback(
    (clientX?: number, clientY?: number) => {
      if (typeof clientX === 'number' && typeof clientY === 'number') {
        const point = getViewportPoint(clientX, clientY);
        if (point) {
          lastPointerPointRef.current = point;
          return point;
        }
      }

      if (lastPointerPointRef.current) {
        return lastPointerPointRef.current;
      }

      const viewport = getScrollContainer();
      if (!viewport) {
        return undefined;
      }

      return {
        x: viewport.clientWidth / 2,
        y: viewport.clientHeight / 2,
      };
    },
    [getScrollContainer, getViewportPoint]
  );

  useEffect(() => {
    const viewport = localViewportRef.current;
    if (!viewport) {
      return;
    }

    const preventBrowserZoom = (event: WheelEvent) => {
      if (!event.ctrlKey) {
        return;
      }

      event.preventDefault();
      const point = getZoomAnchorPoint(event.clientX, event.clientY);
      const zoomFactor = Math.exp(-event.deltaY * 0.01);
      zoomAtPoint(zoomRef.current * zoomFactor, point);
    };

    viewport.addEventListener('wheel', preventBrowserZoom, { passive: false });
    return () => {
      viewport.removeEventListener('wheel', preventBrowserZoom);
    };
  }, [getZoomAnchorPoint, zoomAtPoint]);

  const onPointerDown = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (event.pointerType !== 'touch') {
      return;
    }

    event.currentTarget.setPointerCapture(event.pointerId);
    lastPointerPointRef.current =
      getZoomAnchorPoint(event.clientX, event.clientY) || null;
    pointersRef.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });

    if (pointersRef.current.size === 2) {
      const [first, second] = Array.from(pointersRef.current.values());
      const midpoint =
        getViewportPoint((first.x + second.x) / 2, (first.y + second.y) / 2) || {
          x: 0,
          y: 0,
        };
      startZoomSession(midpoint);
      pinchStateRef.current = {
        startDistance: Math.hypot(second.x - first.x, second.y - first.y),
        startZoom: zoomRef.current,
      };
      panStateRef.current = null;
      event.preventDefault();
      return;
    }

    if (pointersRef.current.size === 1) {
      panStateRef.current = {
        lastX: event.clientX,
        lastY: event.clientY,
      };
    }
  }, [getViewportPoint, getZoomAnchorPoint, startZoomSession]);

  const onPointerMove = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (event.pointerType !== 'touch') {
      return;
    }

    if (!pointersRef.current.has(event.pointerId)) {
      return;
    }

    pointersRef.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });
    lastPointerPointRef.current =
      getZoomAnchorPoint(event.clientX, event.clientY) || null;

    if (pointersRef.current.size === 1 && panStateRef.current) {
      const viewport = getScrollContainer();
      if (!viewport) {
        return;
      }

      event.preventDefault();
      const deltaX = event.clientX - panStateRef.current.lastX;
      const deltaY = event.clientY - panStateRef.current.lastY;

      viewport.scrollLeft -= deltaX;
      viewport.scrollTop -= deltaY;

      panStateRef.current = {
        lastX: event.clientX,
        lastY: event.clientY,
      };
      return;
    }

    if (pointersRef.current.size !== 2 || !pinchStateRef.current) {
      return;
    }

    event.preventDefault();

    const [first, second] = Array.from(pointersRef.current.values());
    const currentDistance = Math.hypot(second.x - first.x, second.y - first.y);
    if (!currentDistance || !pinchStateRef.current.startDistance) {
      return;
    }

    const midpoint = getViewportPoint(
      (first.x + second.x) / 2,
      (first.y + second.y) / 2
    );

    zoomAtPoint(
      pinchStateRef.current.startZoom *
        (currentDistance / pinchStateRef.current.startDistance),
      midpoint,
      true
    );
  }, [getScrollContainer, getViewportPoint, getZoomAnchorPoint, zoomAtPoint]);

  const clearPointer = useCallback((pointerId: number) => {
    pointersRef.current.delete(pointerId);
    if (pointersRef.current.size < 2) {
      pinchStateRef.current = null;
      zoomSessionRef.current = null;
    }
    if (pointersRef.current.size === 1) {
      const [remainingPointer] = Array.from(pointersRef.current.values());
      panStateRef.current = remainingPointer
        ? { lastX: remainingPointer.x, lastY: remainingPointer.y }
        : null;
    } else {
      panStateRef.current = null;
    }
  }, []);

  const controls = useMemo<ZoomableControls>(
    () => ({
      zoom,
      zoomPercent: Math.round(zoom * 100),
      minZoom,
      maxZoom,
      canZoomIn: zoom < maxZoom,
      canZoomOut: zoom > minZoom,
      setZoom,
      zoomIn: () => setZoom(zoom + zoomStep),
      zoomOut: () => setZoom(zoom - zoomStep),
      resetZoom: () => setZoom(1),
      fitWidth: () => setZoom(1),
      zoomAtPoint,
    }),
    [maxZoom, minZoom, setZoom, zoom, zoomAtPoint, zoomStep]
  );

  return (
    <div style={containerStyle}>
      {renderToolbar?.(controls)}
      <div style={viewportShellStyle} className="zoomableViewportShell">
        <div
          ref={localViewportRef}
          style={viewportStyle}
          className="zoomableViewport"
          onMouseMove={(event) => {
            lastPointerPointRef.current =
              getZoomAnchorPoint(event.clientX, event.clientY) || null;
          }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={(event) => clearPointer(event.pointerId)}
          onPointerCancel={(event) => clearPointer(event.pointerId)}
        >
          <div
            ref={contentRef}
            style={{
              ...contentStyle,
              width: `${controls.zoomPercent}%`,
            }}
            className="zoomableContent"
          >
            {children || null}
          </div>
        </div>
        {renderControls?.(controls)}
      </div>
    </div>
  );
};

const containerStyle: React.CSSProperties = {
  width: '100%',
  height: '100%',
  display: 'flex',
  flexDirection: 'column',
  minHeight: 0,
};

const viewportStyle: React.CSSProperties = {
  flex: 1,
  minHeight: 0,
  overflow: 'auto',
  padding: '16px',
  touchAction: 'none',
  overscrollBehavior: 'contain',
  WebkitOverflowScrolling: 'touch',
  maxHeight: '100%',
};

const contentStyle: React.CSSProperties = {
  margin: '0 auto',
  transition: 'width 0.18s ease',
};

const viewportShellStyle: React.CSSProperties = {
  position: 'relative',
  flex: 1,
  minHeight: 0,
};

export default ZoomableComponent;
