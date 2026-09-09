// src/api/section.ts
import { API_BASE_URL } from '../config';

export interface SectionDataType {
  id: string;
  data_type: string;
  date_modified: string;
  content: string;
  is_change_from_user: boolean;
  section_data_instruction: string;
  denseDataType: boolean,
  status: number
  section_data_id?: string;
}

export interface SectionUploadData {
  sectionID: string;
  data_type: string;
  content: string;
  section_data_instruction: string;
}

export interface ReviewPayload {
  section_data_id: string;
  review_text: string;
  score: number;
  date: string;
  issue: string;
}

export interface ReviewCountSummary {
  updateType: number;
  totalReviews: number;
  isMultiSectionChange: number;
}

export interface SectionHistory {
  section_id: string;
  updated_using_history: boolean;
  section_data: SectionDataType;
  user_update?: SectionDataType | null;
  indirect_update_obj?: SectionHistory | null;
  previous_state?: SectionDataType | null;
}

export interface SectionSimilarityMatch {
  section_id: string;
  image_id: string;
  page_number: number;
  section_number: number;
  type: number;
  score: number;
  combined_score: number;
  text_score?: number | null;
  image_score?: number | null;
  content?: string | null;
  markdown?: string | null;
  embedding_count: number;
  image_embedding_count: number;
  bbox: {
    top: number;
    left: number;
    width: number;
    height: number;
  };
}

export interface DocumentSimilarityResponse {
  source_section_id: string;
  document_id: string;
  source_embedding_count: number;
  source_image_embedding_count: number;
  score_weights: {
    text: number;
    image: number;
  };
  matches: SectionSimilarityMatch[];
}


export const fetchSections = async (
  
)=> {

};

export const updateSection = async (
  sectionUploadData: any, sectionID: string, updateUsingHistory: boolean = false
): Promise<SectionDataType[]> => {

  const response = await fetch(
    `${API_BASE_URL}/update-section-data?sectionID=${sectionID}&updateUsingHistory=${updateUsingHistory}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(sectionUploadData),
    }
  );

  if (!response.ok) {
    throw new Error(`HTTP error! status: ${response.status}`);
  }

  const dto = await response.json();
  return dto.map((item: any) => ({
    ...item,
    date_modified: item.date_modified
      ? new Date(item.date_modified).toISOString()
      : new Date().toISOString(),
  }));
};

export const submitReview = async (
  payload: ReviewPayload
): Promise<{ reviewCounts: ReviewCountSummary[] }> => {
  const response = await fetch(`${API_BASE_URL}/reviews`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(`Failed to save review: ${response.status}`);
  }

  return response.json();
};

export const fetchReviewIssues = async (): Promise<string[]> => {
  const response = await fetch(`${API_BASE_URL}/reviews`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
  });

  if (!response.ok) {
    throw new Error(`Failed to load review issues: ${response.status}`);
  }

  const data = await response.json();
  if (Array.isArray(data)) {
    return data.filter((issue): issue is string => typeof issue === 'string');
  }

  if (data && Array.isArray(data.issues)) {
    return data.issues.filter((issue: unknown): issue is string => typeof issue === 'string');
  }

  return [];
};


function parseSectionData(raw: any): SectionDataType {
  return {
    id: raw.id,
    data_type: raw.data_type,
    date_modified: new Date(raw.date_modified).toISOString(),
    content: raw.content,
    status: raw.status,
    is_change_from_user: raw.is_change_from_user,
    section_data_instruction: raw.section_data_instruction,
    denseDataType: raw.denseDataType,
  };
}

function parseHistory(raw: any): SectionHistory {
  const base: SectionHistory = {
    section_id: raw.section_id,
    updated_using_history: raw.updated_using_history,
    section_data: parseSectionData(raw.section_data),
    user_update: raw.user_update ? parseSectionData(raw.user_update) : null,
    previous_state: raw.previous_state ? parseSectionData(raw.previous_state) : null,
    indirect_update_obj: raw.indirect_update_obj
      ? parseHistory(raw.indirect_update_obj)
      : null,
  };
  return base;
}
/**
 * Fetch the history of all generated SectionData for a given section.
 * 
 * @param sectionID the Mongo id of the section
 * @returns array of generated SectionData entries, newest first
 */
export const fetchSectionHistory = async (
  sectionID: string
): Promise<SectionHistory[]> => {
  const url = new URL(`${API_BASE_URL}/sections/history`);
  url.searchParams.set('sectionID', sectionID);

  const response = await fetch(url.toString(), {
    method: 'GET',
    headers: { Accept: 'application/json' },
  });

  if (!response.ok) {
    throw new Error(`Failed to load history: ${response.status}`);
  }

  let historyDtos: any[] = [];

  try {
    const data = await response.json();
    if (Array.isArray(data)) {
      historyDtos = data;
    } else if (data && Array.isArray(data.history)) {
      historyDtos = data.history;
    }
  } catch {
    // invalid JSON or empty → leave as []
  }

  return historyDtos.map(parseHistory);
};

export const fetchDocumentSimilarity = async (
  sectionID: string,
  limit?: number
): Promise<DocumentSimilarityResponse> => {
  const response = await fetch(`${API_BASE_URL}/sections/document-similarity`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      section_id: sectionID,
      include_self: false,
      limit,
    }),
  });

  if (!response.ok) {
    throw new Error(`Failed to load similarity: ${response.status}`);
  }

  return response.json();
};
