\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{hcmut-report}

\DeclareOption*{\PassOptionsToClass{\CurrentOption}{article}}
\ProcessOptions\relax
\LoadClass[12pt,a4paper]{article}

\RequirePackage[utf8]{vntex,inputenc}
\RequirePackage{anyfontsize,amsmath,amssymb}
\RequirePackage[T5]{fontenc}

\RequirePackage{geometry,graphicx,indentfirst,setspace}
\RequirePackage{booktabs}
\RequirePackage[center]{caption}

\RequirePackage{fancyhdr,hyperref}
\RequirePackage[super,square,sort]{natbib}

% Change to '[english,vietnamese]' to use Vietnamese labels
\RequirePackage[vietnamese]{babel}

% Custom commands
\newcommand{\Month}{
  \ifcase \the\month
  \or THÁNG 1
  \or THÁNG 2
  \or THÁNG 3
  \or THÁNG 4
  \or THÁNG 5
  \or THÁNG 6
  \or THÁNG 7
  \or THÁNG 8
  \or THÁNG 9
  \or THÁNG 10
  \or THÁNG 11
  \or THÁNG 12
  \fi
}

\newcommand{\@upperuniname}{Đại học Quốc Gia Thành phố Hồ Chí Minh}
\newcommand{\@uniname}{Trường Đại học Bách Khoa}

\newcommand{\@deptname}{Khoa Khoa học và Kỹ thuật Máy Tính}
\newcommand{\deptname}[1]{\renewcommand{\@deptname}{#1}}

\newcommand{\@coursename}{Course name}
\newcommand{\coursename}[1]{\renewcommand{\@coursename}{#1}}

\newcommand{\@reporttype}{Assignment Report}
\newcommand{\reporttype}[1]{\renewcommand{\@reporttype}{#1}}

\renewcommand{\@title}{Report title}

\newcommand{\@instructor}{Instructor}
\newcommand{\instructor}[1]{\renewcommand{\@instructor}{#1}}

\newcommand{\@class}{Class:\ H (xxxxxxx)}
\newcommand{\class}[1]{\renewcommand{\@class}{#1}}

\newcommand{\@stuname}{STUDENT:\ H (xxxxxxx)}
\newcommand{\stuname}[1]{\renewcommand{\@stuname}{#1}}

\newcommand{\@reportplace}{Thành phố Hồ Chí Minh}
\newcommand{\reportplace}[1]{\renewcommand{\@reportplace}{#1}}

\newcommand{\@reporttime}{\Month \the\year}
\newcommand{\reporttime}[1]{\renewcommand{\@reporttime}{#1}}

% Configurations
%\graphicspath{{graphics/}}

% === START EDIT ===
% Sửa lại lề cho việc đọc online (lề trái = lề phải)
% Tăng chiều cao header để không bị xung đột
\geometry{
  paper=a4paper,
  left=2.5cm,
  right=2.5cm,
  top=2.5cm,
  bottom=2.5cm,
  headheight=45pt, % Tăng chiều cao header
  includeheadfoot=true
}
% === END EDIT ===


\onehalfspacing
\raggedbottom
\renewcommand{\arraystretch}{1.2}

% Set depth of numbering for sections and table of contents
\setcounter{secnumdepth}{3}
\setcounter{tocdepth}{3}

% Set depth of numbering for counters
\AtBeginDocument{\counterwithin{equation}{section}}
\AtBeginDocument{\counterwithin{table}{section}}
\AtBeginDocument{\counterwithin{figure}{section}}

\AtBeginDocument{\renewcommand*\bibname{References}}

\hypersetup{
  colorlinks=true,
  linkcolor=black,
  citecolor=red,
  urlcolor=blue
}

\renewcommand{\headrulewidth}{0.3pt}
\renewcommand{\footrulewidth}{0pt}

\pagestyle{fancy}
\fancyhf{}

% === START EDIT ===
% Xóa bỏ kiểm tra two-side, áp dụng một kiểu header duy nhất cho tất cả các trang
\fancyhead[L]{
    \bfseries
    \begin{tabular}{rl}
      \begin{picture}(25pt,15pt)
        \put(0,-8pt){\includegraphics[width=20pt]{graphics/hcmut.png}}
      \end{picture}
      \begin{tabular}{l}
        \ttfamily\@uniname \\
        \ttfamily\@deptname \\
      \end{tabular}
    \end{tabular}
}
% Xóa các định dạng header không cần thiết khác để đảm bảo tính đồng nhất
\fancyhead[R]{}
\fancyhead[C]{}
% === END EDIT ===

\fancyfoot[C]{\thepage}

% Custom pages and sections
\newcommand{\coverpage}{
  \pagestyle{empty}

  \vspace*{-3\baselineskip}
  \begin{center}
    \MakeUppercase{\@upperuniname}

    \MakeUppercase{\@uniname}

    \MakeUppercase{\@deptname}
    \vfill
    \vspace{3pt}
    \includegraphics[scale=0.4]{graphics/hcmut.png}
    \vfill
    \bfseries
    \begin{tabular}{c}
      \Large\@coursename                                     \\
      {}                                                     \\
      \midrule                                                 \\
      {}                                                     \\
      \Large\@reporttype                                     \\
      {}                                                     \\
      \Huge\parbox[c]{0.8\linewidth}{\centering \@title} \\
      {}                                                     \\
      \bottomrule
    \end{tabular}
    \vfill
    \mdseries
    \begin{tabular}{rll}
      \textbf{Giảng viên hướng dẫn:} \@instructor \\
      \textbf{Lớp:} \@class \\
      \textbf{Sinh viên thực hiện:} \@stuname \\
    \end{tabular}
    \vfill
    \MakeUppercase{\@reportplace, \@reporttime}
  \end{center}

  \clearpage
  \pagestyle{fancy}
}
