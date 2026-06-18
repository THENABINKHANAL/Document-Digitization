import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  LeftOutlined,
  ExpandOutlined,
  MinusOutlined,
  PlusOutlined,
  ReloadOutlined,
  RightOutlined,
} from '@ant-design/icons';
import { Button, Select, Switch, Tag, Tooltip, Typography } from 'antd';
import { useStore } from '../context/StoreContext';
import ZoomableComponent, { ZoomableControls } from './ZoomableComponent';
import { IMAGE_BASE_URL } from '../config.ts';
import './PdfComponent.css';

interface PdfSection {
  id: string;
  type: number;
  width: number;
  height: number;
  top: number;
  left: number;
}

interface PdfImage {
  id: string;
  image_number?: number;
  sections?: PdfSection[];
}

const bboxTypeMapping: Record<number, string> = {
  0: 'text',
  1: 'title',
  2: 'text',
  3: 'table',
  4: 'figure',
};

const PdfComponent: React.FC = () => {
  const { state, dispatch } = useStore();
  const { images: imageList = [], activeEditingDataId } = state as {
    images: PdfImage[];
    activeEditingDataId: string | null;
  };

  const [currentPageIndex, setCurrentPageIndex] = useState(0);
  const [showOverlays, setShowOverlays] = useState(true);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const componentTriggeredRef = useRef(false);
  const pageRefs = useRef<Record<string, HTMLDivElement | null>>({});

  const pages = useMemo(
    () =>
      imageList.map((img, index) => ({
        ...img,
        pageNumber:
          typeof img.image_number === 'number' ? img.image_number + 1 : index + 1,
      })),
    [imageList]
  );

  const activePageIndex = useMemo(() => {
    if (!activeEditingDataId) {
      return -1;
    }

    return pages.findIndex((page) =>
      page.sections?.some((section) => section.id === activeEditingDataId)
    );
  }, [activeEditingDataId, pages]);

  useEffect(() => {
    if (!pages.length) {
      setCurrentPageIndex(0);
      return;
    }

    setCurrentPageIndex((prev) => Math.min(prev, pages.length - 1));
  }, [pages]);

  useEffect(() => {
    const viewportEl = viewportRef.current;
    if (!viewportEl || !pages.length) {
      return;
    }

    const visibleEntries = new Map<string, number>();
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          const target = entry.target as HTMLElement;
          visibleEntries.set(
            target.dataset.pageId || '',
            entry.isIntersecting ? entry.intersectionRatio : 0
          );
        });

        let nextIndex = currentPageIndex;
        let bestRatio = 0;

        pages.forEach((page, index) => {
          const ratio = visibleEntries.get(page.id) || 0;
          if (ratio >= bestRatio) {
            bestRatio = ratio;
            nextIndex = index;
          }
        });

        if (bestRatio > 0) {
          setCurrentPageIndex(nextIndex);
        }
      },
      {
        root: viewportEl,
        threshold: [0.2, 0.4, 0.6, 0.8],
      }
    );

    pages.forEach((page) => {
      const pageEl = pageRefs.current[page.id];
      if (pageEl) {
        observer.observe(pageEl);
      }
    });

    return () => observer.disconnect();
  }, [currentPageIndex, pages]);

  useEffect(() => {
    if (componentTriggeredRef.current) {
      componentTriggeredRef.current = false;
      return;
    }

    if (activeEditingDataId === null) {
      return;
    }

    const overlayEl = document.querySelector(
      `.overlayItem[data-id="${activeEditingDataId}"]`
    );
    if (overlayEl) {
      overlayEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [activeEditingDataId]);

  const goToPage = (index: number) => {
    const page = pages[index];
    const pageEl = page ? pageRefs.current[page.id] : null;
    if (pageEl) {
      pageEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      setCurrentPageIndex(index);
    }
  };

  const getViewportCenterPoint = () => {
    const viewportEl = viewportRef.current;
    if (!viewportEl) {
      return undefined;
    }

    return {
      x: viewportEl.clientWidth / 2,
      y: viewportEl.clientHeight / 2,
    };
  };

  const renderToolbar = () => (
    <div className="pdfToolbar">
      <div className="pdfToolbarGroup">
        <Typography.Text strong>Pages</Typography.Text>
        <Button
          icon={<LeftOutlined />}
          size="small"
          onClick={() => goToPage(Math.max(currentPageIndex - 1, 0))}
          disabled={currentPageIndex <= 0}
        />
        <Select
          size="small"
          className="pdfPageSelect"
          value={pages[currentPageIndex]?.id}
          onChange={(pageId) => {
            const nextIndex = pages.findIndex((page) => page.id === pageId);
            if (nextIndex >= 0) {
              goToPage(nextIndex);
            }
          }}
          options={pages.map((page) => ({
            label: `Page ${page.pageNumber}`,
            value: page.id,
          }))}
          disabled={!pages.length}
        />
        <Button
          icon={<RightOutlined />}
          size="small"
          onClick={() => goToPage(Math.min(currentPageIndex + 1, pages.length - 1))}
          disabled={!pages.length || currentPageIndex >= pages.length - 1}
        />
        <Tag bordered={false} color="default">
          {pages.length ? `${currentPageIndex + 1} / ${pages.length}` : '0 / 0'}
        </Tag>
        {activePageIndex >= 0 && (
          <Tag bordered={false} color="blue">
            Active on page {activePageIndex + 1}
          </Tag>
        )}
      </div>

      <div className="pdfToolbarGroup">
        <Typography.Text strong>Sections</Typography.Text>
        <Tag bordered={false} color="processing">
          {pages[currentPageIndex]?.sections?.length || 0}
        </Tag>
        <Tooltip title="Show or hide detected section overlays">
          <Switch checked={showOverlays} onChange={setShowOverlays} size="small" />
        </Tooltip>
      </div>

    </div>
  );

  const renderFloatingControls = (controls: ZoomableControls) => {
    const centerPoint = getViewportCenterPoint();

    return (
      <div className="pdfFloatingControls">
        <Tag bordered={false} color="blue" className="pdfZoomBadge">
          {controls.zoomPercent}%
        </Tag>
        <Tooltip title="Zoom in">
          <Button
            shape="circle"
            icon={<PlusOutlined />}
            onClick={() =>
              controls.zoomAtPoint(controls.zoom + 0.1, centerPoint)
            }
            disabled={!controls.canZoomIn}
          />
        </Tooltip>
        <Tooltip title="Zoom out">
          <Button
            shape="circle"
            icon={<MinusOutlined />}
            onClick={() =>
              controls.zoomAtPoint(controls.zoom - 0.1, centerPoint)
            }
            disabled={!controls.canZoomOut}
          />
        </Tooltip>
        <Tooltip title="Fit width">
          <Button
            shape="circle"
            icon={<ExpandOutlined />}
            onClick={controls.fitWidth}
            disabled={controls.zoom === 1}
          />
        </Tooltip>
        <Tooltip title="Reset zoom">
          <Button
            shape="circle"
            icon={<ReloadOutlined />}
            onClick={controls.resetZoom}
            disabled={controls.zoom === 1}
          />
        </Tooltip>
      </div>
    );
  };

  return (
    <div style={pdfComponentStyle} className="pdfComp">
      <ZoomableComponent
        minZoom={0.5}
        maxZoom={3}
        zoomStep={0.1}
        viewportRef={viewportRef}
        renderToolbar={renderToolbar}
        renderControls={renderFloatingControls}
      >
        <div
          style={wrapperStyle}
          className={!showOverlays ? 'pdfDocument overlaysHidden' : 'pdfDocument'}
        >
          {pages.map((img, index) => (
            <div
              className="pdfPageCard"
              key={img.id}
              data-page-id={img.id}
              ref={(node) => {
                pageRefs.current[img.id] = node;
              }}
            >
              <div className="pdfPageHeader">
                <span>Page {img.pageNumber}</span>
                <span>{img.sections?.length || 0} sections</span>
              </div>
              <div style={imgWrapperStyle}>
                <img
                  src={`${IMAGE_BASE_URL}/media/images/${img.id}.png`}
                  alt={`Page ${img.pageNumber || index + 1}`}
                  className="pdfPageImage"
                  loading="lazy"
                />
                <div style={overlayHolderStyle}>
                  {img.sections?.map((bbox) => (
                    <div
                      className={`overlayItem ${(bboxTypeMapping as Record<number, string>)[bbox.type]}Overlay ${
                        bbox.id === activeEditingDataId ? 'isActive' : ''
                      }`}
                      data-id={bbox.id}
                      data-kind={bboxTypeMapping[bbox.type] || 'section'}
                      key={bbox.id}
                      style={{
                        width: bbox.width * 100 + '%',
                        top: bbox.top * 100 + '%',
                        left: bbox.left * 100 + '%',
                        height: bbox.height * 100 + '%',
                      }}
                      title={`${bboxTypeMapping[bbox.type] || 'section'}: ${bbox.id}`}
                      onClick={() => {
                        componentTriggeredRef.current = true;
                        dispatch({
                          type: 'SET_ACTIVE_EDITING_DATA_ID',
                          payload: bbox.id !== activeEditingDataId ? bbox.id : null,
                        });
                      }}
                    />
                  ))}
                </div>
              </div>
            </div>
          ))}
        </div>
      </ZoomableComponent>
    </div>
  );
};

const pdfComponentStyle: React.CSSProperties = {
  width: '100%',
  height: '100%',
  minHeight: 0,
};

const wrapperStyle: React.CSSProperties = {
  margin: '0 auto',
};

const imgWrapperStyle: React.CSSProperties = {
  position: 'relative',
};

const overlayHolderStyle: React.CSSProperties = {
  position: 'absolute',
  width: '100%',
  height: '100%',
  top: '0',
  left: '0',
};

export default PdfComponent;
