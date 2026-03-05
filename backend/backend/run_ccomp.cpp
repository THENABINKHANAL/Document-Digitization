#include <array>
#include <cmath>
#include <vector>
#include <map>
#include <optional>
#include <utility>
#include <limits>
#include <algorithm>
#include <numeric>

// ——— Added headers ———
#include <string>            // for std::string
#include <iostream>          // for std::cout, std::cerr
#include <fstream>           // for std::ofstream
#include <opencv2/opencv.hpp> // for cv::Mat, cv::imread, cv::IMREAD_COLOR
// ——————————————————

 // Convert sRGB (0–255) to CIE Lab
 std::array<double, 3> rgb_to_lab(int r, int g, int b) {
     // 1) Normalize to [0,1]
     double rf = r / 255.0;
     double gf = g / 255.0;
     double bf = b / 255.0;

     // 2) Linearize sRGB component
     auto linearize = [](double c) {
         if (c <= 0.04045)
             return c / 12.92;
         else
             return std::pow((c + 0.055) / 1.055, 2.4);
     };

     double r_lin = linearize(rf);
     double g_lin = linearize(gf);
     double b_lin = linearize(bf);

     // 3) Convert to XYZ (D65)
     const std::array<std::array<double, 3>, 3> M = {{
         {0.4124, 0.3576, 0.1805},
         {0.2126, 0.7152, 0.0722},
         {0.0193, 0.1192, 0.9505}
     }};
     std::array<double, 3> xyz;
     xyz[0] = M[0][0]*r_lin + M[0][1]*g_lin + M[0][2]*b_lin;
     xyz[1] = M[1][0]*r_lin + M[1][1]*g_lin + M[1][2]*b_lin;
     xyz[2] = M[2][0]*r_lin + M[2][1]*g_lin + M[2][2]*b_lin;

     // Reference white (D65)
     const std::array<double, 3> white = {0.95047, 1.00000, 1.08883};

     // 4) f(t) helper
     auto f = [](double t) {
         const double delta = 6.0 / 29.0;
         const double delta3 = delta * delta * delta;
         if (t > delta3)
             return std::cbrt(t);
         else
             return t / (3 * delta * delta) + 4.0 / 29.0;
     };

     // Apply f to normalized XYZ
     std::array<double, 3> f_xyz;
     for (int i = 0; i < 3; ++i) {
         f_xyz[i] = f(xyz[i] / white[i]);
     }

     // Compute Lab
     double L = 116.0 * f_xyz[1] - 16.0;
     double a = 500.0 * (f_xyz[0] - f_xyz[1]);
     double b_val = 200.0 * (f_xyz[1] - f_xyz[2]);

     return {L, a, b_val};
 }

 // Compute Delta E (CIEDE2000)
 double delta_e_ciede2000(double L1, double a1, double b1,
                          double L2, double a2, double b2)
 {
     // portable π without relying on non-standard M_PI:
     auto deg2rad = [](double deg) { return deg * std::acos(-1)   / 180.0; };
     auto rad2deg = [](double rad) { return rad * 180.0 / std::acos(-1); };
     auto mean_angle = [](double u, double v) {
         double d1 = (u - v > 180.0) ? -360.0 : 0.0;
         double d2 = (v - u > 180.0) ?  360.0 : 0.0;
         return 0.5 * (u + v + d1 + d2);
     };

     // Step 1: C' and h'
     double C1 = std::hypot(a1, b1);
     double C2 = std::hypot(a2, b2);
     double C_avg = 0.5 * (C1 + C2);

     double G = 0.5 * (1.0 - std::sqrt(std::pow(C_avg, 7) /
                (std::pow(C_avg, 7) + std::pow(25.0, 7))));
     double a1p = (1.0 + G) * a1;
     double a2p = (1.0 + G) * a2;

     double C1p = std::hypot(a1p, b1);
     double C2p = std::hypot(a2p, b2);

     double hp1 = std::atan2(b1, a1p);
     double hp2 = std::atan2(b2, a2p);
     hp1 = rad2deg(hp1);
     hp2 = rad2deg(hp2);
     if (hp1 < 0) hp1 += 360.0;
     if (hp2 < 0) hp2 += 360.0;

     // Step 2: Delta L', Delta C', Delta H'
     double dLp = L2 - L1;
     double dCp = C2p - C1p;
     double dhp = hp2 - hp1;
     if (dhp > 180.0) dhp -= 360.0;
     if (dhp < -180.0) dhp += 360.0;
     double dHp = 2.0 * std::sqrt(C1p * C2p) * std::sin(deg2rad(dhp / 2.0));

     // Step 3: Averages
     double Lp_avg = 0.5 * (L1 + L2);
     double Cp_avg = 0.5 * (C1p + C2p);
     double hp_avg = mean_angle(hp1, hp2);

     // Step 4: Weighting functions
     double T = 1.0
         - 0.17 * std::cos(deg2rad(hp_avg - 30.0))
         + 0.24 * std::cos(deg2rad(2.0 * hp_avg))
         + 0.32 * std::cos(deg2rad(3.0 * hp_avg + 6.0))
         - 0.20 * std::cos(deg2rad(4.0 * hp_avg - 63.0));

     double dTheta = 30.0 * std::exp(-std::pow((hp_avg - 275.0) / 25.0, 2));
     double Rc = 2.0 * std::sqrt(std::pow(Cp_avg, 7) /
                (std::pow(Cp_avg, 7) + std::pow(25.0, 7)));

     double SL = 1.0 + (0.015 * std::pow(Lp_avg - 50.0, 2)) /
                      std::sqrt(20.0 + std::pow(Lp_avg - 50.0, 2));
     double SC = 1.0 + 0.045 * Cp_avg;
     double SH = 1.0 + 0.015 * Cp_avg * T;
     double RT = -std::sin(deg2rad(2.0 * dTheta)) * Rc;

     // Step 5: Final Delta E
     double delta_E = std::sqrt(
         std::pow(dLp / SL, 2) +
         std::pow(dCp / SC, 2) +
         std::pow(dHp / SH, 2) +
         RT * (dCp / SC) * (dHp / SH)
     );

     return delta_E;
 }

 // Compute ΔE₀₀ between two RGB triples
 double get_diff_score(const std::array<int,3>& rgb1,
                       const std::array<int,3>& rgb2)
 {
     auto lab1 = rgb_to_lab(rgb1[0], rgb1[1], rgb1[2]);
     auto lab2 = rgb_to_lab(rgb2[0], rgb2[1], rgb2[2]);
     return delta_e_ciede2000(
         lab1[0], lab1[1], lab1[2],
         lab2[0], lab2[1], lab2[2]
     );
 }

 // Assume Pixel is an RGB triple:
 using Pixel = std::array<int,3>;

 // Fills `indexed` and `index_store` based on color connectivity.
 void getIndexes(
     const std::vector<std::vector<Pixel>>& pixels,
     int height,
     int width,
     std::vector<std::vector<int>>& indexed,
     std::map<int, std::vector<std::pair<int,int>>>& index_store
 ) {
     // initialize
     indexed.assign(height, std::vector<int>(width, -1));
     index_store.clear();
     int indexCount = 1;

     // helper to append a coordinate to index_store[key]
     auto add_to_map = [&](int key, const std::pair<int,int>& coord) {
         index_store[key].push_back(coord);
     };

     for (int i = 0; i < height; ++i) {
         for (int j = 0; j < width; ++j) {
             const Pixel& curPixel = pixels[i][j];

             std::optional<double> left_diff;
             std::optional<double> top_diff;

             if (i != 0) {
                 left_diff = get_diff_score(pixels[i-1][j], curPixel);
             }
             if (j != 0) {
                 top_diff  = get_diff_score(pixels[i][j-1], curPixel);
             }

             bool left_match = left_diff.has_value()
                               && *left_diff < 2.0
                               && indexed[i-1][j] != -1;
             bool top_match  = top_diff.has_value()
                               && *top_diff < 2.0
                               && indexed[i][j-1] != -1;

             if (left_match && top_match) {
                 int idx_left = indexed[i-1][j];
                 int idx_top  = indexed[i][j-1];

                 // If they belong to different groups, merge them
                 if (idx_left != idx_top) {
                     auto it = index_store.find(idx_left);
                     if (it != index_store.end()) {
                         for (auto& coord : it->second) {
                             indexed[coord.first][coord.second] = idx_top;
                             add_to_map(idx_top, coord);
                         }
                         index_store.erase(it);
                     }
                 }
                 // assign the top index to current
                 indexed[i][j] = idx_top;
                 add_to_map(idx_top, {i, j});
             }
             else if (left_match) {
                 int idx = indexed[i-1][j];
                 indexed[i][j] = idx;
                 add_to_map(idx, {i, j});
             }
             else if (top_match) {
                 int idx = indexed[i][j-1];
                 indexed[i][j] = idx;
                 add_to_map(idx, {i, j});
             }
             else {
                 // new region
                 indexed[i][j] = indexCount;
                 add_to_map(indexCount, {i, j});
                 ++indexCount;
             }
         }
     }
 }

 // index_store: map from label → list of (y,x) coordinate pairs
 // Returns a list of bounding boxes [x0, y0, x1, y1]
 std::vector<std::array<int,4>> getBBoxes(
     const std::map<int, std::vector<std::pair<int,int>>>& index_store
 ) {
     std::vector<std::array<int,4>> bboxes;

     for (const auto& kv : index_store) {
         int label = kv.first;
         const auto& coords = kv.second;

         // Skip label 0, or empty coords, or fewer than 0 points (per original logic)
         if (label == 0 || coords.empty() || coords.size() < 0) {
             continue;
         }

         // Find min/max of x and y (coords are stored as (y, x))
         int x0 = std::numeric_limits<int>::max();
         int x1 = std::numeric_limits<int>::min();
         int y0 = std::numeric_limits<int>::max();
         int y1 = std::numeric_limits<int>::min();

         for (const auto& p : coords) {
             int y = p.first;
             int x = p.second;
             x0 = std::min(x0, x);
             x1 = std::max(x1, x);
             y0 = std::min(y0, y);
             y1 = std::max(y1, y);
         }

         int width_  = x1 - x0 + 1;
         int height_ = y1 - y0 + 1;

         // Skip boxes smaller than 20×20
         if (width_ < 20 || height_ < 20) {
             continue;
         }

         bboxes.push_back({ x0, y0, x1, y1 });
     }

     return bboxes;
 }
 static double median(std::vector<double> v) {
     if (v.empty()) return 0.0;
     std::sort(v.begin(), v.end());
     size_t n = v.size();
     if (n % 2 == 1) {
         return v[n / 2];
     }
     else {
         return 0.5 * (v[n / 2 - 1] + v[n / 2]);
     }
 }

 static std::vector<double> clusterPts(const std::vector<double>& pts, double tol) {
     if (pts.empty()) return {};

     // sort and dedupe
     std::vector<double> s = pts;
     std::sort(s.begin(), s.end());
     s.erase(std::unique(s.begin(), s.end()), s.end());

     std::vector<double> clusters;
     std::vector<double> curr;
     curr.push_back(s[0]);
     double mean = s[0];

     for (size_t i = 1; i < s.size(); ++i) {
         double p = s[i];
         if (std::abs(p - mean) <= tol) {
             curr.push_back(p);
             mean = std::accumulate(curr.begin(), curr.end(), 0.0) / curr.size();
         }
         else {
             clusters.push_back(mean);
             curr.clear();
             curr.push_back(p);
             mean = p;
         }
     }
     clusters.push_back(mean);
     return clusters;
 }
 std::vector<std::vector<std::array<double, 4>>> inferTableCells(
     const std::vector<std::array<double, 4>>& input_bboxes,
     double tol_dist = 10.0,
     double tol_area_pct = 0.1,
     std::optional<double> tol_x_opt = std::nullopt,
     std::optional<double> tol_y_opt = std::nullopt
 ) {
     // 0) Remove degenerate boxes
     std::vector<std::array<double, 4>> cleaned;
     cleaned.reserve(input_bboxes.size());
     for (auto& b : input_bboxes) {
         double x1 = b[0], y1 = b[1], x2 = b[2], y2 = b[3];
         double w = std::abs(x2 - x1), h = std::abs(y2 - y1);
         if (w > 1e-3 && h > 1e-3) {
             cleaned.push_back(b);
         }
     }
     if (cleaned.empty()) return {};

     // Precompute centers and areas
     struct Box { double x1, y1, x2, y2, cx, cy, area; };
     std::vector<Box> boxes;
     boxes.reserve(cleaned.size());
     for (auto& b : cleaned) {
         double left = std::min(b[0], b[2]);
         double right = std::max(b[0], b[2]);
         double top = std::min(b[1], b[3]);
         double bottom = std::max(b[1], b[3]);
         double cx = 0.5 * (left + right);
         double cy = 0.5 * (top + bottom);
         double area = (right - left) * (bottom - top);
         boxes.push_back({ left, top, right, bottom, cx, cy, area });
     }

     // Voting for neighbor consistency
     size_t n = boxes.size();
     std::vector<int> votes(n, 0);
     for (size_t i = 0; i < n; ++i) {
         auto& A = boxes[i];
         for (size_t j = 0; j < n; ++j) {
             if (i == j) continue;
             auto& B = boxes[j];
             if (A.area <= 0.0 || B.area <= 0.0) continue;
             if (std::abs(B.area - A.area) / A.area > tol_area_pct) continue;
             // left/right/top/bottom neighbors
             if (std::abs(B.x2 - A.x1) <= tol_dist && std::abs(B.cy - A.cy) <= tol_dist) ++votes[i];
             if (std::abs(B.x1 - A.x2) <= tol_dist && std::abs(B.cy - A.cy) <= tol_dist) ++votes[i];
             if (std::abs(B.y2 - A.y1) <= tol_dist && std::abs(B.cx - A.cx) <= tol_dist) ++votes[i];
             if (std::abs(B.y1 - A.y2) <= tol_dist && std::abs(B.cx - A.cx) <= tol_dist) ++votes[i];
         }
     }

     // Filter boxes with >2 votes
     std::vector<std::array<double, 4>> filtered;
     for (size_t i = 0; i < n; ++i) {
         if (votes[i] > 2) filtered.push_back(cleaned[i]);
     }
     if (filtered.empty()) filtered = cleaned;

     // 1) Determine grid tolerances based on median size
     std::vector<double> widths, heights;
     widths.reserve(filtered.size()); heights.reserve(filtered.size());
     for (auto& b : filtered) {
         widths.push_back(std::abs(b[2] - b[0]));
         heights.push_back(std::abs(b[3] - b[1]));
     }
     double med_w = median(widths);
     double med_h = median(heights);
     double tol_x = tol_x_opt.value_or(med_w * 0.5);
     double tol_y = tol_y_opt.value_or(med_h * 0.5);

     // 2) Collect all edge coordinates
     std::vector<double> xs, ys;
     xs.reserve(filtered.size() * 2);
     ys.reserve(filtered.size() * 2);
     for (auto& b : filtered) {
         xs.push_back(std::min(b[0], b[2]));
         xs.push_back(std::max(b[0], b[2]));
         ys.push_back(std::min(b[1], b[3]));
         ys.push_back(std::max(b[1], b[3]));
     }

     // 3) Cluster into distinct grid lines
     auto x_lines = clusterPts(xs, tol_x);
     auto y_lines = clusterPts(ys, tol_y);
     int n_cols = std::max<int>((int)x_lines.size() - 1, 0);
     int n_rows = std::max<int>((int)y_lines.size() - 1, 0);

     // 4) Place each box into the nearest grid cell
     std::vector<std::vector<std::optional<std::array<double, 4>>>> temp(n_rows,
         std::vector<std::optional<std::array<double, 4>>>(n_cols));
     for (auto& b : filtered) {
         double x1 = b[0], y1 = b[1];
         int col = std::distance(
             x_lines.begin(),
             std::min_element(x_lines.begin(), x_lines.begin() + n_cols,
                 [&](double a, double c) { return std::abs(x1 - a) < std::abs(x1 - c); }
             )
         );
         int row = std::distance(
             y_lines.begin(),
             std::min_element(y_lines.begin(), y_lines.begin() + n_rows,
                 [&](double a, double c) { return std::abs(y1 - a) < std::abs(y1 - c); }
             )
         );
         temp[row][col] = b;
     }

     // 5) Build final 2D grid, filling missing cells by inferred bbox
     std::vector<std::vector<std::array<double, 4>>> grid(n_rows,
         std::vector<std::array<double, 4>>(n_cols)
     );
     for (int i = 0; i < n_rows; ++i) {
         for (int j = 0; j < n_cols; ++j) {
             if (temp[i][j].has_value()) {
                 grid[i][j] = *temp[i][j];
             }
             else {
                 grid[i][j] = { x_lines[j], y_lines[i], x_lines[j + 1], y_lines[i + 1] };
             }
         }
     }

     return grid;
 }


 int main(int argc, char** argv) {
     //if (argc < 2) {
     //    std::cerr << "Usage: " << argv[0] << " <image_path>\n";
     //    return 1;
     //}
     //std::string imagePath = argv[1];


     // choose a default image path
     const std::string defaultImagePath = "C:\\Users\\Public\\ocr\\Dataset\\publaynet\\tes.png";

     // if the user passed an argument, use it; otherwise fall back
     std::string imagePath = (argc >= 2 ? argv[1] : defaultImagePath);

     std::cout << "Loading image: " << imagePath << "\n";

     // 1) Load image
     cv::Mat img = cv::imread(imagePath, cv::IMREAD_COLOR);
     if (img.empty()) {
         std::cerr << "Error: could not load image '" << imagePath << "'\n";
         return 1;
     }
     int height = img.rows;
     int width  = img.cols;

     // 2) Build pixel array (RGB)
     std::vector<std::vector<Pixel>> pixels(height, std::vector<Pixel>(width));
     for (int i = 0; i < height; ++i) {
         for (int j = 0; j < width; ++j) {
             cv::Vec3b v = img.at<cv::Vec3b>(i, j);
             pixels[i][j] = { v[2], v[1], v[0] }; // BGR→RGB
         }
     }

     // 3) Run getIndexes
     std::vector<std::vector<int>> indexed;
     std::map<int, std::vector<std::pair<int,int>>> index_store;
     getIndexes(pixels, height, width, indexed, index_store);

     // 4) Run getBBoxes
     auto intBBoxes = getBBoxes(index_store);

     // 5) Convert to double and run inferTableCells
     std::vector<std::array<double,4>> dblBBoxes;
     dblBBoxes.reserve(intBBoxes.size());
     for (auto &bb : intBBoxes) {
         dblBBoxes.push_back({
             static_cast<double>(bb[0]),
             static_cast<double>(bb[1]),
             static_cast<double>(bb[2]),
             static_cast<double>(bb[3])
         });
     }
     auto cells = inferTableCells(dblBBoxes, 10.0, 0.1, std::nullopt, std::nullopt);

     // 6) Write results to .txt (same base name as input)
     std::string outPath = imagePath;
     auto dot = outPath.find_last_of('.');
     if (dot != std::string::npos) {
         outPath = outPath.substr(0, dot);
     }
     outPath += ".txt";

     std::ofstream ofs(outPath);
     if (!ofs) {
         std::cerr << "Error: could not open output file '" << outPath << "'\n";
         return 1;
     }

     for (const auto& row : cells) {
         for (const auto& c : row) {
             ofs << c[0] << ' '
                 << c[1] << ' '
                 << c[2] << ' '
                 << c[3] << '\n';
         }
         // empty line after each row
         ofs << '\n';
     }

     ofs.close();

     // Optionally report rows×cols rather than total cells:
     size_t rows = cells.size();
     size_t cols = rows ? cells[0].size() : 0;
     std::cout << "Saved " << rows << " rows × " << cols
         << " cols to " << outPath << "\n";
     return 0;
}
