# Field guide: film, calibrate, measure accuracy

Allow about two hours. Take two people: one drives, one films.

## Safety and permission

- Stand well off the road, behind a barrier or on a footbridge. Wear something bright.
- Measure the road only when it is clear, with a second person watching. If it is busy, measure along the shoulder.
- Never drive above the speed limit for a test.
- Ask the owner before you film from a toll plaza or private land.

## 1. Set up the camera

- Use a tripod. Nothing may move during the recording.
- Film from as high as you can: a footbridge or first floor is best.
- Look along the road, not straight across it.
- Use 1080p at 30 frames a second. Turn off slow motion, zoom and stabilisation.

## 2. Measure the rectangle

1. Choose a flat, straight part, 30 to 50 m long. The app refuses a part that is too short for the speed limit.
2. Put a visible mark at each of the four corners.
3. Measure the width across the road and the length along it with a tape.
4. Measure both diagonals. If they differ by more than 20 cm, the corners are not square. Move them.
5. Film the marks for 10 seconds before you remove them.

## 3. Drive past

- Use a phone GPS speed app. Hold a steady speed through the whole rectangle.
- Do at least 10 passes: 3 at 30 km/h, 4 at 40 km/h and 3 at 50 km/h, or other speeds within the limit.
- Note the clock time and GPS speed of every pass, and the time the recording started.
- Repeat at night. Do it in rain if you safely can.

## 4. Work out the error

1. Upload the video, mark the four corners, and measure.
2. Find each test pass in the results table by its video time. Play the video to make sure it is your car. Note its vehicle number.
3. Write the passes in a CSV:

   ```
   job_id,track,true_kmh,condition
   1,7,40,day
   1,,50,day
   ```

   Leave `track` empty when your car was not measured. It then counts as missed.

4. Run `python -m scripts.evaluate drives.csv` and paste the table into README section 6, misses included.
