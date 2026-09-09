import React, { useMemo } from 'react';
import { Button, Checkbox, Empty, Modal, Slider, Spin } from 'antd';
import { IMAGE_BASE_URL } from '../config';
import { DocumentSimilarityResponse, SectionSimilarityMatch } from '../api/sections';
import './DocumentSimilarityModal.css';

interface ViewerSection {
  id: string;
  type: number;
  width: number;
  height: number;
  top: number;
  left: number;
  section_number?: number;
}

interface ViewerImage {
  id: string;
  image_number?: number;
  sections?: ViewerSection[];
}

interface DocumentSimilarityModalProps {
  open: boolean;
  loading: boolean;
  previewMode?: 'document' | 'type';
  sourceSectionId: string;
  images: ViewerImage[];
  similarityData: DocumentSimilarityResponse | null;
  similarityThreshold: number;
  selectedSectionIds: string[];
  onCancel: () => void;
  onConfirm: () => void;
  onToggleSection: (sectionId: string, checked: boolean) => void;
  onTogglePage: (sectionIds: string[], checked: boolean) => void;
  onThresholdChange: (threshold: number) => void;
  onSectionClick?: (sectionId: string) => void;
}

const bboxTypeMapping: Record<number, string> = {
  0: 'text',
  1: 'title',
  2: 'text',
  3: 'table',
  4: 'figure',
};

const formatSectionTypeLabel = (type: number) => {
  const rawType = bboxTypeMapping[type] || 'section';
  return rawType.charAt(0).toUpperCase() + rawType.slice(1);
};

const formatScore = (score?: number | null) =>
  typeof score === 'number' ? score.toFixed(3) : 'N/A';

const formatOptionalScore = (score?: number | null) =>
  typeof score === 'number' ? score.toFixed(3) : null;

const DEFAULT_PAGE_SELECTION_THRESHOLD = 0.78;

const DocumentSimilarityModal: React.FC<DocumentSimilarityModalProps> = ({
  open,
  loading,
  previewMode = 'document',
  sourceSectionId,
  images,
  similarityData,
  similarityThreshold,
  selectedSectionIds,
  onCancel,
  onConfirm,
  onToggleSection,
  onTogglePage,
  onThresholdChange,
  onSectionClick,
}) => {
  const selectedSet = useMemo(() => new Set(selectedSectionIds), [selectedSectionIds]);

  const matchMap = useMemo(() => {
    const nextMap = new Map<string, SectionSimilarityMatch>();
    similarityData?.matches.forEach((match) => {
      nextMap.set(match.section_id, match);
    });
    return nextMap;
  }, [similarityData]);

  const sortedPages = useMemo(() => {
    const pageEntries = images.map((image, index) => {
      const sections = image.sections ?? [];
      const selectableSectionIds = sections
        .filter((section) => section.id !== sourceSectionId)
        .map((section) => section.id);
      const selectedCount = selectableSectionIds.filter((sectionId) =>
        selectedSet.has(sectionId)
      ).length;
      const hasSource = sections.some((section) => section.id === sourceSectionId);
      const scoredSections = sections
        .map((section) => {
          if (section.id === sourceSectionId) {
            return null;
          }
          return matchMap.get(section.id)?.score ?? null;
        })
        .filter((score): score is number => typeof score === 'number');

      const maxScore = scoredSections.length ? Math.max(...scoredSections) : null;

      return {
        ...image,
        pageNumber:
          typeof image.image_number === 'number' ? image.image_number + 1 : index + 1,
        hasSource,
        maxScore,
        selectableSectionIds,
        selectedCount,
      };
    });

    return pageEntries.sort((a, b) => {
      if (a.hasSource !== b.hasSource) {
        return a.hasSource ? -1 : 1;
      }

      const selectedA = a.selectedCount > 0;
      const selectedB = b.selectedCount > 0;
      if (selectedA !== selectedB) {
        return selectedA ? -1 : 1;
      }

      const scoreA = a.maxScore ?? -1;
      const scoreB = b.maxScore ?? -1;
      if (scoreB !== scoreA) {
        return scoreB - scoreA;
      }
      return a.pageNumber - b.pageNumber;
    });
  }, [images, matchMap, selectedSet, sourceSectionId]);

  return (
    <Modal
      open={open}
      width={1180}
      title="Select sections to update"
      onCancel={onCancel}
      footer={[
        <Button key="cancel" onClick={onCancel}>
          Cancel
        </Button>,
        <Button
          key="confirm"
          type="primary"
          onClick={onConfirm}
          disabled={loading || selectedSectionIds.length === 0}
        >
          Apply to {selectedSectionIds.length} selected sections
        </Button>,
      ]}
      destroyOnClose
    >
      {loading && (
        <div className="similarityModalLoading">
          <Spin size="large" />
          <span>Loading document similarity...</span>
        </div>
      )}

      {!loading && !similarityData && (
        <Empty
          description="No similarity preview is available for this section."
          image={Empty.PRESENTED_IMAGE_SIMPLE}
        />
      )}

      {!loading && similarityData && (
        <>
          {previewMode === 'document' && (
            <div className="similarityThresholdPanel">
              <div className="similarityThresholdRow">
                <div className="similarityThresholdContent">
                  <div className="similarityThresholdHeader">
                    <div>
                      <div className="similarityThresholdTitle">Similarity level</div>
                      <div className="similarityThresholdMeta">
                        Sections with a score higher than {similarityThreshold.toFixed(2)} are selected.
                      </div>
                    </div>
                  </div>
                  <Slider
                    min={0}
                    max={1}
                    step={0.01}
                    value={similarityThreshold}
                    tooltip={{ formatter: (value) => value?.toFixed(2) ?? '' }}
                    onChange={(value) => onThresholdChange(Array.isArray(value) ? value[0] : value)}
                  />
                </div>
              </div>
            </div>
          )}

          <div className="similarityModalPages">
            {sortedPages.map((page) => {
            const isPageFullySelected =
              page.selectableSectionIds.length > 0 &&
              page.selectedCount === page.selectableSectionIds.length;
            const isPagePartiallySelected =
              page.selectedCount > 0 && page.selectedCount < page.selectableSectionIds.length;

            return (
              <section className="similarityPageCard" key={page.id}>
                <div className="similarityPageHeader">
                  <div>
                    <div className="similarityPageTitle">Page {page.pageNumber}</div>
                    <div className="similarityPageMeta">
                      {page.sections?.length ?? 0} sections
                      {page.hasSource ? ' · source page' : ''}
                    </div>
                  </div>
                  <Checkbox
                    checked={isPageFullySelected}
                    indeterminate={isPagePartiallySelected}
                    disabled={page.selectableSectionIds.length === 0}
                    onChange={(event) =>
                      onTogglePage(page.selectableSectionIds, event.target.checked)
                    }
                  >
                    Select
                  </Checkbox>
                </div>

                <div className="similarityPageImageWrap">
                  <div className="similarityPageStage">
                    <img
                      src={`${IMAGE_BASE_URL}/media/images/${page.id}.png`}
                      alt={`Page ${page.pageNumber}`}
                      className="similarityPageImage"
                      loading="lazy"
                    />
                    <div className="similarityOverlayLayer">
                      {(page.sections ?? []).map((section) => {
                        const match = matchMap.get(section.id);
                        const isSource = section.id === sourceSectionId;
                        const isSelected = selectedSet.has(section.id);
                        const sectionType = bboxTypeMapping[section.type] || 'section';
                        const sectionTypeLabel = formatSectionTypeLabel(section.type);
                        const combinedScore = isSource ? 1 : match?.combined_score;
                        const overlayScore =
                          previewMode === 'type'
                            ? formatOptionalScore(combinedScore)
                            : formatScore(combinedScore);

                        return (
                          <div
                            key={section.id}
                            className={`similarityOverlay ${
                              isSource
                                ? 'isSource'
                                : isSelected
                                  ? 'isSelected'
                                  : 'isVisible'
                            }`}
                            style={{
                              width: `${section.width * 100}%`,
                              height: `${section.height * 100}%`,
                              top: `${section.top * 100}%`,
                              left: `${section.left * 100}%`,
                            }}
                            title={`${sectionType} ${section.id} ${
                              overlayScore
                                ? `(combined ${overlayScore})`
                                : ''
                            }`}
                          >
                            <button
                              type="button"
                              className="similarityOverlayHitbox"
                              onClick={() => onSectionClick?.(section.id)}
                            />
                            <div className="similarityOverlayLabel">
                              <span>
                                {isSource
                                  ? `Source: ${sectionTypeLabel}`
                                  : `#${section.section_number ?? match?.section_number ?? ''}: ${sectionTypeLabel}`}
                              </span>
                              {!isSource && overlayScore && <strong>{overlayScore}</strong>}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>

                <div className="similarityPageFooter">
                  <span className="similarityPageScore">
                    {previewMode === 'type'
                      ? page.maxScore === null
                        ? ''
                        : `Top ${formatScore(page.maxScore)}`
                      : `Top ${formatScore(page.maxScore)}`}
                  </span>
                  <span className="similarityPageCount">
                    {page.selectedCount}/{page.selectableSectionIds.length} selected
                    {page.maxScore !== null && page.maxScore >= DEFAULT_PAGE_SELECTION_THRESHOLD
                      ? ' · auto'
                      : ''}
                  </span>
                </div>

                <div className="similaritySectionList">
                  {(page.sections ?? [])
                    .slice()
                    .sort((a, b) => {
                      const aIsSource = a.id === sourceSectionId;
                      const bIsSource = b.id === sourceSectionId;
                      if (aIsSource !== bIsSource) {
                        return aIsSource ? -1 : 1;
                      }

                      const aSelected = selectedSet.has(a.id);
                      const bSelected = selectedSet.has(b.id);
                      if (aSelected !== bSelected) {
                        return aSelected ? -1 : 1;
                      }

                      const aNumber = a.section_number ?? Number.MAX_SAFE_INTEGER;
                      const bNumber = b.section_number ?? Number.MAX_SAFE_INTEGER;
                      return aNumber - bNumber;
                    })
                    .map((section) => {
                    const match = matchMap.get(section.id);
                    const isSource = section.id === sourceSectionId;
                    const isSelected = selectedSet.has(section.id);
                    const combinedScore = isSource ? 1 : match?.combined_score;
                    const textScore = isSource ? 1 : match?.text_score;
                    const imageScore = isSource ? 1 : match?.image_score;
                    const sectionTypeLabel = formatSectionTypeLabel(section.type);
                    const formattedCombinedScore =
                      previewMode === 'type'
                        ? formatOptionalScore(combinedScore)
                        : formatScore(combinedScore);
                    const formattedTextScore =
                      previewMode === 'type'
                        ? formatOptionalScore(textScore)
                        : formatScore(textScore);
                    const formattedImageScore =
                      previewMode === 'type'
                        ? formatOptionalScore(imageScore)
                        : formatScore(imageScore);

                    return (
                      <label
                        key={section.id}
                        className={`similaritySectionRow ${isSelected ? 'isSelected' : ''} ${isSource ? 'isSource' : ''}`}
                      >
                        <Checkbox
                          checked={isSource || isSelected}
                          disabled={isSource}
                          onChange={(event) =>
                            onToggleSection(section.id, event.target.checked)
                          }
                        />
                        <button
                          type="button"
                          className="similaritySectionRowButton"
                          onClick={() => onSectionClick?.(section.id)}
                        >
                          <span className="similaritySectionRowTop">
                            <span className="similaritySectionRowTitle">
                              {isSource
                                ? `Source: ${sectionTypeLabel}`
                                : `#${section.section_number ?? match?.section_number ?? ''}: ${sectionTypeLabel}`}
                            </span>
                            {formattedCombinedScore && (
                              <span className="similaritySectionRowScore">
                                {formattedCombinedScore}
                              </span>
                            )}
                          </span>
                          <span className="similaritySectionRowMeta">
                            {bboxTypeMapping[section.type] || 'section'}
                            {formattedTextScore ? ` · T ${formattedTextScore}` : ''}
                            {formattedImageScore ? ` · I ${formattedImageScore}` : ''}
                          </span>
                        </button>
                      </label>
                    );
                  })}
                </div>
              </section>
            );
            })}
          </div>
        </>
      )}
    </Modal>
  );
};

export default DocumentSimilarityModal;
