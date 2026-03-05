// color_utils.cpp
// Converted from Python to C++
// Requires OpenCV for image I/O and k-means clustering.

#include <opencv2/opencv.hpp>
#include <vector>
#include <map>
#include <tuple>
#include <cmath>
#include <random>

using namespace cv;
using namespace std;

// ----------------------------------------
// 1) Convert sRGB (0–255) to CIE LAB
// ----------------------------------------
tuple<double,double,double> rgbToLab(int R, int G, int B) {
    // 1) Normalize
    double rgb[3] = { R/255.0, G/255.0, B/255.0 };

    // 2) Linearize sRGB
    auto linearize = [](double c) {
        if (c <= 0.04045)
            return c / 12.92;
        else
            return pow((c + 0.055) / 1.055, 2.4);
    };
    double rgbLin[3] = { linearize(rgb[0]),
                         linearize(rgb[1]),
                         linearize(rgb[2]) };

    // 3) sRGB → XYZ (D65)
    const double M[3][3] = {
        {0.4124, 0.3576, 0.1805},
        {0.2126, 0.7152, 0.0722},
        {0.0193, 0.1192, 0.9505}
    };
    double xyz[3] = { 0, 0, 0 };
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j)
            xyz[i] += M[i][j] * rgbLin[j];

    // Reference white D65
    const double white[3] = { 0.95047, 1.00000, 1.08883 };

    // 4) XYZ → Lab helper f()
    auto f = [](double t) {
        const double delta = 6.0/29.0;
        if (t > pow(delta,3))
            return cbrt(t);
        else
            return t / (3 * delta*delta) + 4.0/29.0;
    };
    double fxyz[3];
    for (int i = 0; i < 3; ++i)
        fxyz[i] = f(xyz[i] / white[i]);

    double L = 116.0 * fxyz[1] - 16.0;
    double a = 500.0 * (fxyz[0] - fxyz[1]);
    double b = 200.0 * (fxyz[1] - fxyz[2]);

    return make_tuple(L,a,b);
}

// ----------------------------------------
// 2) Compute ΔE (CIEDE2000)
// ----------------------------------------
double deltaE00(double L1, double a1, double b1,
                double L2, double a2, double b2)
{
    auto deg2rad = [](double deg){ return deg * M_PI / 180.0; };
    auto rad2deg = [](double rad){ return rad * 180.0 / M_PI; };
    auto meanAngle = [&](double u, double v){
        return 0.5 * (u + v
            + ((u - v) > 180.0 ? -360.0 : 0.0)
            + ((v - u) > 180.0 ?  360.0 : 0.0));
    };

    // Step 1: C', h'
    double C1 = hypot(a1, b1);
    double C2 = hypot(a2, b2);
    double Cavg = 0.5 * (C1 + C2);
    double G = 0.5 * (1.0 - sqrt( pow(Cavg,7) / (pow(Cavg,7) + pow(25.0,7)) ));

    double a1p = (1.0 + G) * a1;
    double a2p = (1.0 + G) * a2;
    double C1p = hypot(a1p, b1);
    double C2p = hypot(a2p, b2);

    double hp1 = fmod(rad2deg(atan2(b1, a1p)) + 360.0, 360.0);
    double hp2 = fmod(rad2deg(atan2(b2, a2p)) + 360.0, 360.0);

    // Step 2: ΔL', ΔC', ΔH'
    double dLp = L2 - L1;
    double dCp = C2p - C1p;
    double dhp = hp2 - hp1;
    if      (dhp >  180.0) dhp -= 360.0;
    else if (dhp < -180.0) dhp += 360.0;
    double dHp = 2.0 * sqrt(C1p * C2p) * sin(deg2rad(dhp/2.0));

    // Step 3: Averages
    double LpAvg = 0.5 * (L1 + L2);
    double CpAvg = 0.5 * (C1p + C2p);
    double hpAvg = meanAngle(hp1, hp2);

    // Step 4: Weighting
    double T = 1 - 0.17 * cos(deg2rad(hpAvg - 30))
                 + 0.24 * cos(deg2rad(2*hpAvg))
                 + 0.32 * cos(deg2rad(3*hpAvg + 6))
                 - 0.20 * cos(deg2rad(4*hpAvg - 63));

    double dTheta = 30 * exp(- pow((hpAvg - 275)/25, 2));
    double Rc = 2 * sqrt( pow(CpAvg,7) / (pow(CpAvg,7) + pow(25.0,7)) );

    double Sl = 1 + (0.015 * pow(LpAvg - 50,2)) / sqrt(20 + pow(LpAvg - 50,2));
    double Sc = 1 + 0.045 * CpAvg;
    double Sh = 1 + 0.015 * CpAvg * T;
    double Rt = - sin(deg2rad(2 * dTheta)) * Rc;

    // Step 5: Final ΔE00
    double deltaE = sqrt(
        pow(dLp/Sl, 2) +
        pow(dCp/Sc, 2) +
        pow(dHp/Sh, 2) +
        Rt * (dCp/Sc) * (dHp/Sh)
    );
    return deltaE;
}

// Wrapper: compute ΔE00 directly from two RGB triples
double getDiffScore(const Vec3b& rgb1, const Vec3b& rgb2) {
    auto [L1,a1,b1] = rgbToLab(rgb1[0], rgb1[1], rgb1[2]);
    auto [L2,a2,b2] = rgbToLab(rgb2[0], rgb2[1], rgb2[2]);
    return deltaE00(L1,a1,b1, L2,a2,b2);
}

// ----------------------------------------
// 3) Background color by corner sampling
// ----------------------------------------
Vec3i getBackgroundColorCorner(const string& imagePath, int sampleSize=10) {
    Mat img = imread(imagePath, IMREAD_COLOR);
    cvtColor(img, img, COLOR_BGR2RGB);
    int h = img.rows, w = img.cols;

    Vec3d sumColor(0,0,0);
    int count = 0;
    auto sampleRegion = [&](int y0, int x0) {
        for (int y = y0; y < y0 + sampleSize; ++y)
            for (int x = x0; x < x0 + sampleSize; ++x) {
                Vec3b px = img.at<Vec3b>(y, x);
                sumColor += Vec3d(px);
                ++count;
            }
    };

    sampleRegion(0, 0);                 // top-left
    sampleRegion(0, w - sampleSize);   // top-right
    sampleRegion(h - sampleSize, 0);   // bottom-left
    sampleRegion(h - sampleSize, w - sampleSize); // bottom-right

    Vec3i meanColor;
    meanColor[0] = int(sumColor[0] / count);
    meanColor[1] = int(sumColor[1] / count);
    meanColor[2] = int(sumColor[2] / count);
    return meanColor;
}

// ----------------------------------------
// 4) Background color via k-means
// ----------------------------------------
Vec3i getBackgroundColorKMeans(const string& imagePath,
                               int nClusters=3, double sampleFrac=0.1)
{
    Mat img = imread(imagePath, IMREAD_COLOR);
    cvtColor(img, img, COLOR_BGR2RGB);
    Mat pixels = img.reshape(1, img.rows * img.cols);
    pixels.convertTo(pixels, CV_32F);

    int total = pixels.rows;
    int nSamples = int(total * sampleFrac);

    // Random sampling of rows
    std::mt19937 rng(0);
    vector<int> idx(total);
    iota(idx.begin(), idx.end(), 0);
    shuffle(idx.begin(), idx.end(), rng);
    Mat sample(nSamples, 3, CV_32F);
    for (int i = 0; i < nSamples; ++i)
        pixels.row(idx[i]).copyTo(sample.row(i));

    // k-means clustering
    Mat labels, centers;
    kmeans(sample, nClusters, labels,
           TermCriteria(TermCriteria::EPS+TermCriteria::MAX_ITER, 10, 1.0),
           3, KMEANS_PP_CENTERS, centers);

    // Count cluster sizes
    vector<int> counts(nClusters, 0);
    for (int i = 0; i < labels.rows; ++i)
        counts[ labels.at<int>(i,0) ]++;

    int best = int(max_element(counts.begin(), counts.end()) - counts.begin());
    Vec3f c = centers.row(best);
    return Vec3i(int(c[0]), int(c[1]), int(c[2]));
}

// ----------------------------------------
// 5) Connected-component indexing by color distance
// ----------------------------------------
pair< map<int, vector<pair<int,int>>>, Mat >
getIndexes(const string& imagePath)
{
    Mat img = imread(imagePath, IMREAD_COLOR);
    cvtColor(img, img, COLOR_BGR2RGB);
    int h = img.rows, w = img.cols;

    Mat indexed(h, w, CV_32S, Scalar(-1));
    map<int, vector<pair<int,int>>> indexStore;
    int indexCount = 1;
    Vec3i bgColor = getBackgroundColorKMeans(imagePath);

    auto addToMap = [&](int key, pair<int,int> val) {
        indexStore[key].push_back(val);
    };

    for (int i = 0; i < h; ++i) {
        for (int j = 0; j < w; ++j) {
            Vec3b cur = img.at<Vec3b>(i,j);
            // (background logic commented out per original)
            optional<double> leftDiff, topDiff;
            if (i > 0) {
                Vec3b left = img.at<Vec3b>(i-1, j);
                leftDiff = getDiffScore(left, cur);
            }
            if (j > 0) {
                Vec3b top = img.at<Vec3b>(i, j-1);
                topDiff = getDiffScore(top, cur);
            }

            bool leftConn = leftDiff && *leftDiff < 2 && indexed.at<int>(i-1,j) != -1;
            bool topConn  = topDiff  && *topDiff  < 2 && indexed.at<int>(i,j-1) != -1;

            if (leftConn && topConn) {
                int lblLeft = indexed.at<int>(i-1,j);
                int lblTop  = indexed.at<int>(i,j-1);
                if (lblLeft != lblTop) {
                    // merge regions
                    for (auto& p : indexStore[lblLeft]) {
                        indexed.at<int>(p.first, p.second) = lblTop;
                        addToMap(lblTop, p);
                    }
                    indexStore.erase(lblLeft);
                }
                indexed.at<int>(i,j) = lblTop;
                addToMap(lblTop, {i,j});
            }
            else if (leftConn) {
                int lbl = indexed.at<int>(i-1,j);
                indexed.at<int>(i,j) = lbl;
                addToMap(lbl, {i,j});
            }
            else if (topConn) {
                int lbl = indexed.at<int>(i,j-1);
                indexed.at<int>(i,j) = lbl;
                addToMap(lbl, {i,j});
            }
            else {
                indexed.at<int>(i,j) = indexCount;
                addToMap(indexCount, {i,j});
                ++indexCount;
            }
        }
    }

    return { indexStore, indexed };
}
